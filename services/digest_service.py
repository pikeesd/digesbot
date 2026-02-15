import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlparse

from openai import OpenAI

from services.rule_engine import ClassifiedMessage, RuleEngine
from storage.db import MessageRecord
from storage.repository import Repository

TICKER_RE = re.compile(r"\$([A-Z]{2,10})")
URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)
WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{2,}")
STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "will",
    "have",
    "into",
    "about",
    "after",
    "before",
    "token",
    "crypto",
}


@dataclass
class DigestCluster:
    key: str
    messages: list[ClassifiedMessage]


class DigestService:
    def __init__(self, repo: Repository) -> None:
        self._repo = repo
        self._model = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip() or "gpt-5-mini"
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self._client = OpenAI(api_key=api_key) if api_key else None

    def run(self, user_id: int, hours: int, max_clusters: int = 20) -> str:
        started_at = datetime.now()
        print(f"[digest] llm_enabled={bool(self._client)} model={self._model}")
        #self._ensure_test_messages(user_id)
        messages = self._repo.list_messages_for_period(user_id=user_id, period_hours=hours, now=started_at)
        print(f"[digest] messages_in_period={len(messages)} period_hours={hours}")

        rules = self._repo.list_rules(user_id)
        classified = [RuleEngine.classify_message(item, rules) for item in messages]
        selected = [item for item in classified if item.level in {"L3", "L4"}]
        print(f"[digest] l3_l4_messages={len(selected)}")

        clusters = self._clusterize(selected, max_clusters=max_clusters)
        print(f"[digest] clusters={len(clusters)} max_clusters={max_clusters}")

        llm_calls = 0
        output_lines = [f"Дайджест за последние {hours} ч.", f"Сформирован: {started_at.strftime('%Y-%m-%d %H:%M:%S')}"]
        if not clusters:
            output_lines.append("- Данных недостаточно: нет сообщений за выбранный период.")
        else:
            for idx, cluster in enumerate(clusters, start=1):
                extract_json, used_extract_llm = self._llm_extract(cluster)
                llm_calls += 1 if used_extract_llm else 0

                bullets, used_digest_llm = self._llm_digest(cluster, extract_json)
                llm_calls += 1 if used_digest_llm else 0

                output_lines.append(f"\nКластер {idx}: {cluster.key}")
                output_lines.extend(f"- {line}" for line in bullets[:3])

        print(f"[digest] llm_calls={llm_calls}")
        digest_text = "\n".join(output_lines)

        self._repo.set_last_digest(
            user_id=user_id,
            digest_text=digest_text,
            hours=hours,
            period_hours=hours,
            created_at=started_at.strftime("%Y-%m-%d %H:%M:%S"),
        )
        return digest_text

    def _clusterize(self, items: list[ClassifiedMessage], max_clusters: int) -> list[DigestCluster]:
        buckets: dict[str, list[ClassifiedMessage]] = defaultdict(list)
        for item in items:
            key = self._cluster_key(item.message.text)
            buckets[key].append(item)

        clusters = [DigestCluster(key=key, messages=values) for key, values in buckets.items()]
        clusters.sort(key=lambda c: len(c.messages), reverse=True)
        return clusters[:max_clusters]

    def _cluster_key(self, text: str) -> str:
        domain = self._extract_domain(text)
        if domain:
            return f"domain:{domain}"

        ticker_match = TICKER_RE.search(text)
        if ticker_match:
            return f"ticker:{ticker_match.group(1)}"

        words = [w.lower() for w in WORD_RE.findall(text)]
        filtered = [w for w in words if w not in STOPWORDS]
        if not filtered:
            return "topic:unknown"
        top_terms = sorted(filtered[:3])
        return "topic:" + "_".join(top_terms)

    def _extract_domain(self, text: str) -> str | None:
        for url in URL_RE.findall(text):
            host = (urlparse(url).hostname or "").lower()
            if host.startswith("www."):
                host = host[4:]
            if host:
                return host
        return None

    def _llm_extract(self, cluster: DigestCluster) -> tuple[dict, bool]:
        fallback = {
            "cluster_key": cluster.key,
            "facts": [],
            "entities": [],
            "tickers": [],
            "links": [],
            "time_refs": [],
            "unknown_fields": ["facts", "entities", "tickers", "links", "time_refs"],
        }
        if not self._client:
            return fallback, False

        messages_payload = [
            {"id": item.message.message_id, "text": item.message.text, "created_at": item.message.created_at.isoformat()}
            for item in cluster.messages
        ]
        prompt = (
            "Extract structured facts ONLY from input messages. "
            "Never invent or infer facts not present explicitly. "
            "If field has no evidence, set it to 'unknown' or []. "
            "Return ONLY strict JSON object with keys: cluster_key, facts, entities, tickers, links, time_refs, unknown_fields.\n\n"
            f"Cluster key: {cluster.key}\n"
            f"Messages JSON: {json.dumps(messages_payload, ensure_ascii=False)}"
        )
        try:
            response = self._client.responses.create(model=self._model, input=prompt)
            parsed = self._parse_json_response(response.output_text or "")
            if isinstance(parsed, dict):
                return parsed, True
        except Exception:
            return fallback, False

        return fallback, False
    def _llm_digest(self, cluster: DigestCluster, extracted: dict) -> tuple[list[str], bool]:
        fallback = [
            f"Тема: {cluster.key}.",
            "Ключевые строки (сырьё):",
        ]
        for m in cluster.messages[:3]:
            fallback.append((m.message.text or "")[:200].replace("\n", " "))
        if not self._client:
            return fallback, False

        prompt = (
            "Create 1-3 concise digest bullets in Russian ONLY from the provided extracted JSON. "
            "Do not add facts that are absent. If data is missing, write 'unknown'. "
            "Output as plain lines, one bullet per line, without numbering.\n\n"
            f"Extracted JSON: {json.dumps(extracted, ensure_ascii=False)}"
        )
        try:
            response = self._client.responses.create(model=self._model, input=prompt)
            lines = [line.strip("— ").strip() for line in (response.output_text or "").splitlines()]
            lines = [ln for ln in lines if ln]
            if lines:
                return lines[:3], True
        except Exception:
            return fallback, False

        return fallback, False

    def _parse_json_response(self, text: str) -> dict | None:
        raw = text.strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.startswith("json"):
                raw = raw[4:].strip()
        try:
            value = json.loads(raw)
            if isinstance(value, dict):
                return value
        except Exception:
            return None
        return None

    def _ensure_test_messages(self, user_id: int) -> None:
        existing = self._repo.list_messages_for_period(user_id=user_id, period_hours=24 * 365)
        if existing:
            return
        now = datetime.now()
        self._repo.add_message(
            user_id=user_id,
            text="Binance confirms $ABC listing at 14:00 UTC. Details: https://www.binance.com/en/support/announcement/abc",
            source="test_data",
            created_at=now - timedelta(hours=3),
        )
        self._repo.add_message(
            user_id=user_id,
            text="ProjectX announces partnership with YZ Labs. Thread: https://x.com/projectx/status/123",
            source="test_data",
            created_at=now - timedelta(hours=2),
        )
        self._repo.add_message(
            user_id=user_id,
            text="Security incident reported by protocol example.org, losses unknown.",
            source="test_data",
            created_at=now - timedelta(hours=1),
        )