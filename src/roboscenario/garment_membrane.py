"""Continuum stretching and bending candidate for the existing sewn shell."""

from xml.etree import ElementTree as ET


def membrane_xml(source_xml, *, timestep=0.001):
    if timestep not in (0.00025, 0.0005, 0.001, 0.002):
        raise ValueError("Choose a declared implicit continuum-shell timestep")
    root = ET.fromstring(source_xml)
    flex = root.find("./deformable/flex[@name='cotton_tee']")
    elasticity = flex.find("elasticity") if flex is not None else None
    if elasticity is None or elasticity.get("elastic2d") != "bend":
        raise ValueError("Refine the declared bending/edge-constraint garment source")
    equality = root.find("equality")
    edge = equality.find("flex[@flex='cotton_tee']") if equality is not None else None
    if edge is None:
        raise ValueError("The source edge-constraint model is missing")
    equality.remove(edge)
    if not len(equality):
        root.remove(equality)
    elasticity.set("elastic2d", "both")
    root.find("option").set("timestep", str(timestep))
    return ET.tostring(root, encoding="unicode")
