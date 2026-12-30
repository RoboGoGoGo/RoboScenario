"""Index multi-step kitchen activities without overwriting duplicate identifiers."""

from .baking_jobs import BAKING
from .banquet_jobs import BANQUET
from .covered_jobs import COVERED
from .meal_jobs import MEALS
from .procedure_jobs import WASH_SERVICE
from .range_jobs import STOVETOP
from .sequence_jobs import SEQUENCES
from .service_jobs import COOKING, DINING, WASHING
from .surface_jobs import CLEANING

GROUPS = (
    DINING,
    WASHING,
    COOKING,
    MEALS,
    CLEANING,
    BAKING,
    SEQUENCES,
    COVERED,
    WASH_SERVICE,
    STOVETOP,
    BANQUET,
)
ACTIVITIES = {item.name: item for group in GROUPS for item in group}
if len(ACTIVITIES) != sum(map(len, GROUPS)):
    raise ValueError("Duplicate kitchen activity identifier")
