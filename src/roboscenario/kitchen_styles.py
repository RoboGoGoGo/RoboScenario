"""Original room finish palettes, independent of native donor fixture styling."""

from itertools import product

THEMES = (
    ("limewash", (.68,.56,.41), (.88,.85,.76), (.87,.87,.82), (.41,.49,.41)),
    ("slate", (.36,.43,.45), (.76,.79,.78), (.27,.29,.32), (.39,.47,.54)),
    ("terracotta", (.57,.36,.25), (.89,.79,.64), (.69,.51,.38), (.43,.42,.27)),
    ("coastal", (.71,.66,.57), (.82,.89,.89), (.67,.78,.76), (.32,.49,.57)),
    ("spruce", (.40,.30,.24), (.82,.85,.78), (.77,.80,.73), (.34,.53,.40)),
    ("loft", (.58,.58,.55), (.72,.67,.64), (.38,.37,.37), (.55,.36,.26)),
    ("porcelain", (.74,.72,.70), (.91,.90,.86), (.72,.68,.66), (.57,.59,.60)),
    ("midcentury", (.60,.38,.25), (.90,.82,.62), (.55,.51,.47), (.29,.38,.35)),
    ("graphite", (.45,.43,.42), (.73,.76,.80), (.27,.28,.30), (.38,.40,.53)),
    ("sandstone", (.76,.69,.56), (.85,.77,.68), (.71,.63,.57), (.57,.42,.34)),
)

RECIPES = (
    ("wood", "paint", "stone", "paint"),
    ("tile", "paint", "stone", "wood"),
    ("stone", "tile", "paint", "paint"),
    ("wood", "tile", "stone", "wood"),
    ("tile", "paint", "wood", "paint"),
)

PALETTES = tuple(f"{theme[0]}-{recipe+1}" for theme, recipe in product(THEMES, range(len(RECIPES))))


def palette_record(name):
    if name not in PALETTES:
        raise ValueError("Choose one of the original kitchen palettes")
    theme, recipe = divmod(PALETTES.index(name), len(RECIPES))
    colors = THEMES[theme][1:]
    roles = ("floor", "wall", "worktop", "cabinet")
    values = {}
    for index, (role, rgb, pattern) in enumerate(zip(roles, colors, RECIPES[recipe], strict=True)):
        shade = (-.028, .015, .026, -.012, .006)[recipe]
        values[role] = {"pattern": pattern, "rgb": [round(min(.96, max(.1,x+shade)), 4) for x in rgb],
                        "repeat": (2, 2, 1, 1)[index], "seed": 1163+theme*601+recipe*71+index*13}
    return values
