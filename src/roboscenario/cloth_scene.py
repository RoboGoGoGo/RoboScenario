"""Unpinned cloth with native shell bending, contact friction and self-contact."""

from .fiber_scene import FiberScene
from .material_appearance import cloth_surface


class ClothScene(FiberScene):
    mode = "cloth"
    solver = "Frictional cloth shell"

    def __init__(self):
        n = 25
        uv = " ".join(f"{i / (n - 1)} {j / (n - 1)}" for i in range(n) for j in range(n))
        surface = cloth_surface()
        fabric = surface["texture"]
        repeat = " ".join(map(str, surface["repeat"]))
        collars = []
        for side in (-1, 1):
            y = side * 0.30
            for sign in (-1, 1):
                for pos, size in (
                    ((sign * 0.022, y, 0), (0.004, 0.026, 0.012)),
                    ((0, y + sign * 0.022, 0), (0.018, 0.004, 0.012)),
                ):
                    collars.append(
                        f'<geom type="box" pos="{" ".join(map(str, pos))}" size="{" ".join(map(str, size))}" mass="0" rgba=".38 .40 .41 1"/>'
                    )
            collars.append(
                f'<geom type="box" pos="0 {side * 0.264} 0" size=".01 .014 .012" mass="0" rgba=".38 .40 .41 1"/>'
            )
        xml = f'''<mujoco model="Unpinned cloth support">
          <option timestep=".001" integrator="discrete" iterations="200" tolerance="1e-8" jacobian="sparse"/>
          <size memory="256M"/>
          <visual><global offwidth="768" offheight="512"/><quality shadowsize="2048"/>
            <headlight ambient=".35 .35 .35" diffuse=".6 .6 .6"/></visual>
          <asset><texture name="linen" type="2d" file="{fabric}"/>
            <material name="{surface["material"]}" texture="linen" rgba="1 1 1 1" texrepeat="{repeat}" specular=".05"/>
          </asset><worldbody>
            <light pos="1 -2 4" dir="-.2 .3 -1" diffuse=".8 .8 .8"/>
            <geom name="floor" type="plane" size="3 3 .1" rgba=".6 .57 .51 1" friction=".7 .01 .001"/>
            <geom name="worktop" type="box" pos="0 0 .77" size=".55 .425 .05" rgba=".52 .37 .24 1" friction=".7 .01 .001"/>
            <geom type="box" pos="0 .25 .38" size=".51 .15 .37" rgba=".30 .43 .38 1"/>
            <geom type="capsule" fromto="0 -.3 .82 0 -.3 1.4" size=".012" rgba=".24 .27 .28 1"/>
            <geom type="capsule" fromto="0 .3 .82 0 .3 1.4" size=".012" rgba=".24 .27 .28 1"/>
            <body name="rail" pos="0 0 1">
              <joint name="clamp_slide" type="slide" axis="0 0 1" range="0 .24" damping="4"/>
              <geom name="support" type="capsule" fromto="0 -.25 0 0 .25 0" size=".025" mass="1" friction=".7 .01 .001" rgba=".24 .27 .28 1"/>
              {"".join(collars)}
            </body>
            <flexcomp name="towel" type="grid" dim="2" count="{n} {n} 1"
              spacing="{0.4 / (n - 1)} {0.4 / (n - 1)} .01" pos="0 0 1.10" radius=".0025"
              mass=".064" material="{surface["material"]}" texcoord="{uv}">
              <elasticity young="2e6" poisson=".3" thickness=".0006" elastic2d="bend" damping=".01"/>
              <edge equality="true" solref=".004 1" solimp=".9999 .9999 .0001"/>
              <contact selfcollide="auto" passive="true" condim="3" friction=".7 .01 .001"
                solref=".004 1" solimp=".99 .999 .0001"/>
            </flexcomp>
          </worldbody><actuator>
            <position joint="clamp_slide" kp="1200" kv="70" ctrlrange="0 .24"/>
          </actuator></mujoco>'''
        self.initialize(xml)
