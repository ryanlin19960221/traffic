export default function ({data, parentElement, setTriggerValue}) {
  const canvas = parentElement.querySelector("#frame");
  const tool = parentElement.querySelector("#tool");
  const hint = parentElement.querySelector("#hint");
  const submit = parentElement.querySelector("#submit");
  const ctx = canvas.getContext("2d");
  const colors = {box:"#39e9a5", buffer:"#ffbf61", lane:"#66bcff", centerline:"#bfeaff"};
  const img = new Image();
  let points = [];
  tool.value = data.tool;
  const expected = () => (tool.value.endsWith("_seed") || tool.value === "remove_waiting") ? 1 : 4;
  function draw() {
    if (img.complete && img.naturalWidth) {
      ctx.drawImage(img, 0, 0);
      ctx.lineWidth = Math.max(3, canvas.width / 440);
      function outline(coords, color, closed) {
        if (!coords.length) return;
        ctx.beginPath();
        ctx.moveTo(...coords[0]);
        for (const p of coords.slice(1)) ctx.lineTo(...p);
        if (closed) ctx.closePath();
        ctx.strokeStyle = color;
        ctx.stroke();
      }
      ctx.save();
      ctx.lineWidth = Math.max(1.5,canvas.width/500);
      for (const contour of data.turn_paint || []) outline(contour,"#df83ff",true);
      ctx.restore();
      (data.lanes || []).forEach((lane,i) => {
        outline(lane.polygon,colors.lane,true);
        ctx.fillStyle = "rgba(35,148,230,0.17)";
        ctx.fill();
        outline(lane.direction,colors.centerline,false);
        const [[x,y],[u,v]] = lane.direction;
        const angle = Math.atan2(v-y,u-x);
        for (const turn of (lane.directed === false ? [] : [-0.48,0.48])) {
          outline([[u-12*Math.cos(angle+turn),v-12*Math.sin(angle+turn)],[u,v]],colors.centerline,false);
        }
        ctx.font = "bold 16px sans-serif";
        ctx.fillStyle = "#102d49";
        ctx.fillRect(x,y-18,35,20);
        ctx.fillStyle = "#fff";
        ctx.fillText("L"+(i+1),x+4,y-2);
      });
      (data.waiting || []).forEach((polygon,i) => {
        outline(polygon,colors.box,true);
        ctx.fillStyle = colors.box;
        ctx.font = "18px sans-serif";
        ctx.fillText("W"+(i+1),polygon[0][0],polygon[0][1]+14);
      });
      for (const [name, color] of Object.entries(colors)) {
        outline(data.regions[name] || [], color, name !== "centerline");
      }
      ctx.font = Math.max(22, canvas.width / 60) + "px sans-serif";
      ctx.fillStyle = colors.box;
      (data.regions.box || []).forEach(([x,y], i) => ctx.fillText(i + 1, x + 10, y - 9));
      outline(points, "#ffffff", points.length === 4);
      points.forEach(([x,y], i) => {
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(x,y,Math.max(5,canvas.width/280),0,2*Math.PI);
        ctx.fill();
        ctx.font = Math.max(20, canvas.width / 65) + "px sans-serif";
        ctx.fillText(i + 1, x + 10, y - 9);
      });
    }
    hint.textContent = expected() === 1 ? "" : points.length + " / 4 個點";
    parentElement.querySelector("#undo").hidden = expected() === 1;
    submit.hidden = expected() === 1;
    submit.disabled = points.length !== expected();
  }
  img.onload = () => {
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    draw();
  };
  img.src = data.image;
  tool.onchange = () => { points = []; draw(); };
  canvas.onclick = (event) => {
    const bounds = canvas.getBoundingClientRect();
    if (points.length >= expected()) points = [];
    points.push([
      Math.min(canvas.width - 1, Math.floor((event.clientX - bounds.left) * canvas.width / bounds.width)),
      Math.min(canvas.height - 1, Math.floor((event.clientY - bounds.top) * canvas.height / bounds.height)),
    ]);
    if (expected() === 1) setTriggerValue("edit", {tool:tool.value, points, source:data.source});
    draw();
  };
  parentElement.querySelector("#undo").onclick = () => { points.pop(); draw(); };
  submit.onclick = () => {
    if (points.length === expected()) setTriggerValue("edit", {tool: tool.value, points, source: data.source});
  };
  draw();
  return () => { img.onload = null; canvas.onclick = null; };
}
