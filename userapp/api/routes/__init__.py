from userapp.api.routes.forms import router as forms_router
from .groups import router as groups_router
from .managed import router as managed_router
from .pi_projects import router as pi_projects_router
from .projects import router as projects_router
from .security import router as security_router
from .submit_nodes import router as submit_nodes_router
from .users import router as users_router
from .tokens import router as tokens_router
from .webhooks import router as webhooks_router
from .routes import router as routes_router
from .fields_of_science import router as fields_of_science_router
from .college_and_departments import router as college_and_departments_router

all_routers = [
    routes_router,
    forms_router,
    groups_router,
    managed_router,
    pi_projects_router,
    projects_router,
    security_router,
    submit_nodes_router,
    users_router,
    tokens_router,
    webhooks_router,
    fields_of_science_router,
    college_and_departments_router
]
