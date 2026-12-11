"""Dimensioned pantry packages with original visual meshes and MuJoCo contacts."""

from dataclasses import dataclass
from math import cos, pi, sin
from xml.etree.ElementTree import Element, SubElement, tostring

from .kitchen_cookware import number_list


@dataclass(frozen=True)
class Package:
    name: str
    shape: str
    size: tuple[float, float, float]
    mass: float
    finish: tuple[float, float, float, float]

    def __post_init__(self):
        if not self.name.replace("_", "").isalnum() or self.shape not in ("can", "carton"):
            raise ValueError("Use a named can or carton design")
        x, y, z = self.size
        if not (0.045 <= y <= x <= .105 and .052 <= z <= .192 and .07 <= self.mass <= .58):
            raise ValueError("Pantry dimensions and loaded mass must remain in the calibrated range")
        if self.shape == "can" and x != y:
            raise ValueError("Cans use circular sections")
        if len(self.finish) != 4 or not all(0 <= value <= 1 for value in self.finish):
            raise ValueError("Pantry packaging needs a bounded RGBA finish")


def pantry_packages():
    colors = ((.58, .22, .14, 1), (.29, .50, .24, 1), (.15, .43, .60, 1), (.77, .64, .28, 1),
              (.54, .32, .49, 1), (.35, .34, .30, 1), (.37, .59, .54, 1), (.74, .51, .34, 1))
    cans = (("tomato_can",.073,.108,.39), ("peas_can",.070,.097,.32), ("beans_can",.078,.117,.46),
            ("corn_can",.074,.073,.28), ("pineapple_can",.089,.115,.56), ("tuna_can",.079,.052,.16),
            ("olives_can",.061,.112,.27), ("pumpkin_can",.085,.104,.49))
    cartons = (("oat_milk_carton", .082,.065,.186,.54), ("cocoa_carton",.072,.049,.148,.24),
               ("tea_carton",.095,.058,.102,.10), ("rice_carton",.089,.056,.172,.51),
               ("broth_carton",.081,.058,.178,.43), ("crackers_carton",.105,.055,.151,.29),
               ("sugar_carton",.088,.065,.143,.52), ("pasta_carton",.098,.053,.190,.44))
    return {item.name:item for item in (
        *(Package(n,"can",(x,x,z),m,colors[i]) for i,(n,x,z,m) in enumerate(cans)),
        *(Package(n,"carton",(x,y,z),m,colors[(i+2)%8]) for i,(n,x,y,z,m) in enumerate(cartons)),
    )}


def section(shape, x, y):
    if shape == "can":
        return [(x*cos(i*pi/24), y*sin(i*pi/24)) for i in range(48)]
    b = .0024
    return [(x,y-b),(x-b,y),(-x+b,y),(-x,y-b),(-x,-y+b),(-x+b,-y),(x-b,-y),(x,-y+b)]


def skin(spec, levels, region, *, printed=False):
    x,y,_ = spec.size
    rings = [[(a,b,z) for a,b in section(spec.shape,x/2-inset,y/2-inset)] for z,inset in levels]
    ringsize = len(rings[0])
    vertices = [vertex for ring in rings for vertex in ring]
    vertices.extend(((0.,0.,levels[0][0]),(0.,0.,levels[-1][0])))
    tris = []
    for i in range(len(rings)-1):
        for j in range(ringsize):
            a,b = i*ringsize+j, i*ringsize+(j+1)%ringsize
            tris.extend(((a,b,a+ringsize),(b,b+ringsize,a+ringsize)))
    for j in range(ringsize):
        k = (j+1)%ringsize
        start = (len(rings)-1)*ringsize
        tris.extend(((len(vertices)-2,k,j),(len(vertices)-1,start+j,start+k)))
    lines = [f"# Original RoboScenario {spec.name} {region}, units meters",f"o {region}"]
    lines.extend("v "+number_list(v) for v in vertices)
    if printed:
        # Separate texture indices avoid a seam chord on the wrapped label.
        u = tuple(j/ringsize for j in range(ringsize+1)) if spec.shape=="can" else (
            0.,.045,.455,.470,.535,.545,.955,.970,1.,
        )
        for r in range(len(rings)):
            lines.extend("vt "+number_list((value,r/(len(rings)-1))) for value in u)
        lines.append("vt .5 .5")
        used = len(tris)-2*ringsize
        for i,face in enumerate(tris):
            seam = i<used and (i//2)%ringsize==ringsize-1
            uv = []
            for idx in face:
                row,col = divmod(idx,ringsize)
                uv.append(len(rings)*(ringsize+1) if idx>=len(rings)*ringsize
                          else row*(ringsize+1)+(ringsize if seam and col==0 else col))
            lines.append("f "+" ".join(f"{a+1}/{b+1}" for a,b in zip(face,uv,strict=True)))
    else:
        lines.extend("f "+" ".join(str(index+1) for index in face) for face in tris)
    return ("\n".join(lines)+"\n").encode()


def package_scene(spec, *, native=False, printed=False):
    x,y,h = spec.size
    model = Element("mujoco", {"model":spec.name})
    SubElement(model,"option",{"timestep":".002","integrator":"implicitfast"})
    assets = SubElement(model,"asset")
    world = SubElement(model,"worldbody")
    parent = SubElement(world,"body") if native else world
    body = SubElement(parent,"body",{"name":"object" if native else spec.name,
                                     "pos":"0 0 0" if native else "0 0 .028"})
    if not native:
        SubElement(body,"freejoint",{"name":"package_free"})
        SubElement(world,"geom",{"name":"bench","type":"plane","size":".4 .4 .02","rgba":".32 .34 .35 1"})
    collision = {"name":"package_contact","type":"cylinder" if spec.shape=="can" else "box",
                 "pos":number_list((0,0,h/2)),"mass":number_list((spec.mass,)),"group":"0" if native else "3",
                 "condim":"4","friction":".61 .007 .00015","solref":".006 1"}
    collision["size"] = number_list((x/2-.0007,h/2) if spec.shape=="can" else (x/2-.0013,y/2-.0013,h/2))
    SubElement(body,"geom",collision)
    metal = (.57,.61,.63,1)
    paper = (.76,.68,.54,1)
    trim = tuple(min(1., .65*c+.33) for c in spec.finish[:3])+(1.,)
    if spec.shape == "can":
        regions = (
            ("toe",((0,.0018),(.0019,.0001),(.005,.0001),(.0056,.0014)),metal,.59),
            ("label",((.0056,.00125),(h*.64,.00125)),spec.finish,.26),
            ("stripe",((h*.64,.00125),(h*.73,.00125)),trim,.28),
            ("crown",((h*.73,.00125),(h-.0057,.00125),(h-.0035,0),(h-.001,0),(h,.0021)),metal,.62),
        )
    else:
        regions = (
            ("toe",((0,.0008),(.002,0),(.010,0)),paper,.15),
            ("label",((.010,0),(h*.66,0)),spec.finish,.22),
            ("stripe",((h*.66,0),(h*.75,0)),trim,.21),
            ("crown",((h*.75,0),(h-.003,0),(h,.0017)),paper,.20),
        )
    files = {}
    if printed:
        from .kitchen_pantry_labels import print_label

        files["print.png"] = print_label(spec)
        SubElement(assets,"texture",{"name":"package_print","type":"2d","file":"print.png"})
    for name, levels, color, shine in regions:
        textured = printed and name=="label"
        files[name+".obj"] = skin(spec,levels,name,printed=textured)
        SubElement(assets,"mesh",{"name":name+"_mesh","file":name+".obj"})
        SubElement(assets,"material",{"name":name+"_finish","rgba":"1 1 1 1" if textured else number_list(color),
                                      "specular":number_list((shine,)),"shininess":".44",
                                      **({"texture":"package_print","texuniform":"false"} if textured else {})})
        SubElement(body,"geom",{"name":name+"_visual","type":"mesh","mesh":name+"_mesh",
                                 "material":name+"_finish","group":"1","mass":"0","contype":"0","conaffinity":"0"})
    if native:
        SubElement(body,"geom",{"name":"reg_bbox","type":"box","group":"0","mass":"0","contype":"0",
                                 "conaffinity":"0","rgba":"0 0 0 0","pos":number_list((0,0,h/2)),
                                 "size":number_list((x/2,y/2,h/2))})
        for name, point in (("bottom_site",(0,0,0)),("top_site",(0,0,h)),("horizontal_radius_site",(x/2,y/2,0))):
            SubElement(parent,"site",{"name":name,"pos":number_list(point),"size":".001","rgba":"0 0 0 0"})
    return tostring(model,encoding="unicode"),files
