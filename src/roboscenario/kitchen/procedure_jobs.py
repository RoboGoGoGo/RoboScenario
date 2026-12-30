"""Activities in which only selected transfers involve washing or cooking."""

from dataclasses import dataclass

from .jobs import BRUSHES, CITRUS, CUPS, SPONGES, TONGS
from .meal_jobs import COVERS
from .service_jobs import FORKS, KNIVES, NAPKINS, PEARS, PEPPERS, TOMATOES, WASHING, Activity

PARERS = ("citrus_knife", "fruit_parer", "utility_knife")
SOAP = ("citrus_pump", "mint_pump", "unscented_pump")


@dataclass(frozen=True)
class Procedure(Activity):
    processed: tuple[int, ...] = ()
    technique: str = ""

    def __post_init__(self):
        if (
            not self.between
            or not self.processed
            or any(i not in range(len(self.moves)) for i in self.processed)
            or tuple(sorted(set(self.processed))) != self.processed
        ):
            raise ValueError("Choose each processed transfer once in performance order")

    @property
    def steps(self):
        groups = []
        for i, (_, pick, place) in enumerate(self.moves):
            groups.append(pick)
            if i in self.processed:
                groups.extend(self.between)
            groups.append(place)
        return tuple(groups)


def sink(name, label, goal, processed, *moves):
    return Procedure(name, label, "sink", goal, moves, WASHING[0].between, processed, "rinse")


WASH_SERVICE = (
    sink(
        "pack_rinsed_vegetables",
        "Wash the tomato and pepper, drain them into the vegetable tin and fit the lid",
        "snack_tin",
        (0, 1),
        (TOMATOES, "Pick up the tomato", "Set it at the back of the tin"),
        (PEPPERS, "Take the pepper", "Set it at the front"),
        (COVERS, "Take the dry lid by the knob", "Cover both vegetables"),
    ),
    sink(
        "set_clean_cutlery",
        "Lay out a dry napkin, then rinse a fork and spreader and set them behind it",
        "flatware_board",
        (1, 2),
        (NAPKINS, "Lift the folded napkin", "Lay it along the near edge"),
        (FORKS, "Lift the fork", "Rest it on the left side behind the napkin"),
        (KNIVES, "Lift the spreader", "Lay it on the right beside the fork"),
    ),
    sink(
        "rinse_matching_cups",
        "Rinse the bases of two cups, seat each on a saucer and bring the serving tongs",
        "tea_station",
        (0, 1),
        (CUPS, "Collect the first empty cup", "Center it on the far saucer"),
        (CUPS, "Collect the second cup", "Center it on the near saucer"),
        (TONGS, "Take the clean tongs", "Lay them alongside both cups"),
    ),
    sink(
        "prep_juicing_board",
        "Wash two fruits and lay out the small knife alongside them on the prep board",
        "juice_station",
        (0, 1),
        (CITRUS, "Lift the citrus", "Move it to the far end of the board"),
        (PEARS, "Pick up the other fruit", "Set it nearer the edge"),
        (PARERS, "Grasp the knife handle", "Lay the blade pointing away beside the fruit"),
    ),
    sink(
        "stock_sink_caddy",
        "Rinse the sponge and brush, then stock the draining rack with dish soap",
        "sink_caddy",
        (0, 1),
        (SPONGES, "Lift the sponge", "Leave it in the front section"),
        (BRUSHES, "Take the brush", "Lay it in the long section"),
        (SOAP, "Grasp the soap dispenser", "Stand it behind the sponge"),
    ),
)
