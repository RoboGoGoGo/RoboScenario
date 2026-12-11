"""Render deterministic, original print layouts for simulated pantry packaging."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


def print_label(package):
    width,height = 768,256
    base = tuple(round(c*255) for c in package.finish[:3])
    ink, paper = (36,34,28), (240,225,190)
    label = Image.new("RGB",(width,height),base)
    draw = ImageDraw.Draw(label)
    title = ImageFont.load_default(size=32)
    subtitle = ImageFont.load_default(size=17)
    micro = ImageFont.load_default(size=11)
    words = package.name.rsplit("_",1)[0].replace("_"," ").upper()
    recipe = sum((i+1)*ord(letter) for i,letter in enumerate(package.name))
    for i in range(2):
        x = i*width//2
        c = x+width//4
        panel = (x+40,19,x+343,235)
        draw.rounded_rectangle(panel,radius=12,fill=paper,outline=ink,width=2)
        draw.text((c,35),"ROBO PANTRY / WORKSHOP EDITION",font=micro,fill=ink,anchor="mt")
        draw.line((x+60,58,x+323,58),fill=ink,width=2)
        draw.text((c,82),words,font=title,fill=ink,anchor="mt")
        draw.polygon([(c-45,169),(c-7,121),(c+24,158),(c+43,137),(c+60,169)],fill=base)
        draw.ellipse((c+25,117,c+39,131),fill=base)
        draw.text((c,178),f"CONTENTS  {package.mass*1000:.0f} g",font=subtitle,fill=ink,anchor="mt")
        for j in range(35):
            x0 = c-52+j*3
            if (recipe*(j+3)+j*j)%13<8:
                draw.rectangle((x0,206,x0+j%2+1,222),fill=ink)
        draw.line((x+16,0,x+16,height),fill=tuple(round(c*.88) for c in base),width=2)
    payload = BytesIO()
    label.save(payload,format="PNG",compress_level=6)
    return payload.getvalue()
