from handlers.channels import router as channels_router
from handlers.digest import router as digest_router
from handlers.history import router as history_router
from handlers.menu import router as menu_router
from handlers.rules import router as rules_router


routers = [
    menu_router,
    channels_router,
    rules_router,
    digest_router,
    history_router,
]
