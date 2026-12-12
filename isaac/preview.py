"""Package existing room renders into a portable offline viewer."""
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "runs"
ROOMS = {
    "Laundry": "laundry-v2-final-preview",
    "Living room": "living-room-look-v4",
    "Bedroom": "bedroom-look-v4",
}
PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>RoboScenario · Room preview</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#11161b;color:#f7f7fa;font:16px system-ui}
main{width:min(1060px,95vw);margin:auto}header,nav,footer{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header{padding:20px 0;justify-content:space-between}strong{font-size:21px;letter-spacing:-.7px}
small{color:#b2bdc9}button{font:inherit;color:#c3cdd6;background:#212b33;cursor:pointer;padding:9px 14px;border:0;border-radius:8px}
button:hover{background:#354553}button[aria-pressed=true]{color:#0d302a;background:#87ecd0}
img{display:block;width:100%;max-height:67vh;object-fit:contain;background:#0b0f13;border-radius:12px;margin:14px 0}
footer{margin:16px 0;color:#a9bac8;font-size:14px}#views button{font-size:14px}
</style>
<main><header><strong>RoboScenario</strong><small>Offline preview · Saved camera views</small></header>
<nav id="rooms" aria-label="Room"></nav>
<img id="frame" alt="Room overview">
<nav id="views" aria-label="Camera"></nav>
<footer>Use the left and right arrow keys to switch cameras.</footer></main>
<script>
const data=ROOM_DATA, frame=document.querySelector('#frame');
let room=Object.keys(data)[0], index=0;
function buttons(id,labels,selected,choose){
 document.querySelector(id).replaceChildren(...labels.map((label,i)=>{
  const b=document.createElement('button');
  b.textContent=label; b.setAttribute('aria-pressed',i===selected);
  b.onclick=()=>{choose(i);document.querySelector(id).children[i].focus()}; return b;
 }));
}
function show(){
 const rooms=Object.keys(data), views=Object.keys(data[room]);
 buttons('#rooms',rooms,rooms.indexOf(room),i=>{room=rooms[i];index=0;show()});
 buttons('#views',views,index,i=>{index=i;show()});
 frame.alt=room+' · '+views[index];frame.src=data[room][views[index]];
}
document.addEventListener('keydown',e=>{
 if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
  const count=Object.keys(data[room]).length;
  index=(index+count+(e.key==='ArrowRight'?1:-1))%count;show();
 }
});
show();
</script></html>"""


def main():
    data = {}
    for room, folder in ROOMS.items():
        paths = sorted((ROOT / folder).glob("*.png"), key=lambda p: (p.stem != "overview", p.name))
        if not paths:
            raise SystemExit(f"Missing saved renders in {folder}")
        data[room] = {
            p.stem.title(): "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()
            for p in paths
        }
    output = ROOT / "room-preview.html"
    output.write_text(PAGE.replace("ROOM_DATA", json.dumps(data)))
    print(output)


if __name__ == "__main__":
    main()
