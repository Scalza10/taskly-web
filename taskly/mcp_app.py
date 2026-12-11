"""The knight as an MCP App (SEP-1865): a self-contained view Claude can show beside get_game's answer.

Spec: ui:// resource, mimeType text/html;profile=mcp-app, tool _meta.ui.resourceUri. The view posts
ui/initialize to its host, then ui/notifications/initialized, and gets ui/notifications/tool-result.
It reports its height with ui/notifications/size-changed (a host keeps the frame at a default height
otherwise: Duet showed only the top 100px), and takes the theme from hostContext, else the device's.
It paints its whole background itself: what's behind a frame is the host's choice (white in Duet's dark chat).
"""

KNIGHT_URI = "ui://taskly/knight.html"
KNIGHT_MIME = "text/html;profile=mcp-app"
# No outside domains at all: the view draws everything itself.
KNIGHT_META = {"ui": {"csp": {"connectDomains": [], "resourceDomains": [], "frameDomains": [], "baseUriDomains": []},
                      "prefersBorder": False}}
GAME_TOOL_META = {"ui": {"resourceUri": KNIGHT_URI}, "ui/resourceUri": KNIGHT_URI}

KNIGHT_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Taskly knight</title>
<style>
  :root { color-scheme: light; --panel: #f1e5cf; --text: #4a3b2a; }
  :root[data-theme="dark"] { color-scheme: dark; --panel: #1f1d22; --text: #f1e5cf; }
  html, body { margin: 0; background: var(--panel); font-family: system-ui, sans-serif; color: var(--text); }
  figure { margin: 0; padding: 8px 8px 10px; text-align: center; }
  canvas { display: block; width: 100%; max-width: 480px; height: auto; margin: 0 auto; border-radius: 12px; }
  figcaption { margin-top: 8px; font-size: 15px; line-height: 20px; }
  /* A host that fixes the height: the scene shrinks so the caption still fits. */
  :root[data-fixed] canvas { width: auto; max-width: 100%; height: calc(100vh - 46px); }
</style></head>
<body><figure><canvas id="c" width="360" height="200" role="img" aria-label="Your knight at camp"></canvas>
<figcaption id="cap">Waiting for your knight...</figcaption></figure>
<script>
(function () {
  var canvas = document.getElementById("c"), ctx = canvas.getContext("2d"), cap = document.getElementById("cap");
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var ARMOR = {leather: "#a9744a", chain: "#9aa3a8", scale: "#6f8f8a", plate: "#c3c9d1", gilded: "#d9a93c"};
  var SCENE = {light: {sky: "#fbf3e4", ground: "#c9a878", legs: "#5b4a3a"}, dark: {sky: "#2d3140", ground: "#4d3f33", legs: "#8a7562"}};
  var VERDICT = {cleared: "Cleared \\u2705", open: "In progress", rested: "Rested \\ud83d\\udd25"};
  var root = document.documentElement, night = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");
  var state = null, tick = 0, timer = null, ready = false, theme = night && night.matches ? "dark" : "light", sent = "";

  function rect(x, y, w, h, c) { ctx.fillStyle = c; ctx.fillRect(x, y, w, h); }
  function circle(x, y, r, c) { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.fill(); }

  function draw() {
    var knight = (state && state.knight) || {}, pose = knight.pose || "idle", props = (knight.props || []).length;
    var armor = ARMOR[knight.armor] || ARMOR.leather, scene = SCENE[theme];
    ctx.clearRect(0, 0, 360, 200);
    rect(0, 0, 360, 200, scene.sky);
    rect(0, 150, 360, 50, scene.ground);
    for (var i = 0; i < Math.min(props, 10); i++) {            // one little banner per prop
      var bx = 20 + i * 30;
      rect(bx, 108, 2, 42, "#7a5c3a");
      rect(bx + 2, 108, 14, 10, i % 2 ? "#c46a4a" : "#d9a93c");
    }
    var flick = calm ? 0 : Math.sin(tick / 4) * 3;              // campfire
    rect(262, 142, 36, 7, "#7a5c3a");
    circle(280, 134, 12 + flick, "#e8893a");
    circle(280, 138, 7 + flick / 2, "#f6c453");
    var kx = pose === "rest" ? 180 : 150, lift = pose === "victory" ? -6 + (calm ? 0 : Math.sin(tick / 3) * 3) : 0;
    if (pose === "rest") {                                      // sitting by the fire
      rect(kx - 14, 124, 28, 26, armor); circle(kx, 112, 12, "#f0cfa8"); rect(kx - 13, 100, 26, 8, armor);
    } else {                                                    // standing
      rect(kx - 12, 114 + lift, 10, 36, scene.legs); rect(kx + 2, 114 + lift, 10, 36, scene.legs);
      rect(kx - 15, 78 + lift, 30, 40, armor); circle(kx, 66 + lift, 12, "#f0cfa8");
      rect(kx - 13, 52 + lift, 26, 10, armor);
      if (pose === "victory") { rect(kx + 15, 40 + lift, 4, 40, "#b8c0c8"); rect(kx + 10, 76 + lift, 14, 4, "#7a5c3a"); }
      else { rect(kx + 17, 82, 4, 36, "#b8c0c8"); }
    }
  }

  function describe() {
    if (!state || !state.knight) { cap.textContent = "No knight to show yet."; return; }
    var verdict = VERDICT[state.day && state.day.verdict] || "";
    var level = state.hero && state.hero.level ? "Level " + state.hero.level : "";
    cap.textContent = [level, verdict].filter(Boolean).join(" \\u00b7 ") || "Your knight is at camp.";
    canvas.setAttribute("aria-label", "Your knight, " + state.knight.pose + ", in " + state.knight.armor + " armor. " + cap.textContent);
  }

  function show(result) {
    var data = result && result.structuredContent;
    if (!data && result && result.content) {
      for (var i = 0; i < result.content.length && !data; i++) {
        try { data = JSON.parse(result.content[i].text); } catch (e) {}
      }
    }
    if (data && data.result && !data.knight) { data = data.result; }
    state = data;
    try { describe(); draw(); } catch (e) { cap.textContent = "Could not draw the knight."; }
    if (!calm && !timer) { timer = setInterval(function () { tick++; try { draw(); } catch (e) {} }, 120); }
  }

  function send(message) { window.parent.postMessage(Object.assign({jsonrpc: "2.0"}, message), "*"); }

  // The host's context, whole when it starts and then only what changed.
  function follow(context) {
    if (!context) { return; }
    if (context.theme === "dark" || context.theme === "light") { theme = context.theme; }
    if (context.containerDimensions) { root.toggleAttribute("data-fixed", "height" in context.containerDimensions); }
    paint();
  }

  function paint() {
    root.setAttribute("data-theme", theme);
    try { draw(); } catch (e) {}
    resized();
  }

  // Tells the host how tall the card is. max-content: the height it wants, not the frame's.
  function resized() {
    if (!ready) { return; }
    root.style.height = "max-content";
    var height = Math.ceil(root.getBoundingClientRect().height), width = Math.ceil(window.innerWidth);
    root.style.height = "";
    if (!height || sent === width + "x" + height) { return; }
    sent = width + "x" + height;
    send({method: "ui/notifications/size-changed", params: {width: width, height: height}});
  }

  window.addEventListener("message", function (event) {
    var m = event.data;
    if (!m || m.jsonrpc !== "2.0") { return; }
    if (m.method === "ui/notifications/tool-result") { show(m.params); }
    else if (m.method === "ui/resource-teardown" && m.id !== undefined) { send({id: m.id, result: {}}); }
    else if (m.method === "ui/notifications/host-context-changed") { follow(m.params); }
    else if (m.id === 1 && m.result) {
      send({method: "ui/notifications/initialized", params: {}});
      ready = true;
      follow(m.result.hostContext || {});
    }
  });

  describe();
  paint();
  if (window.ResizeObserver) { new ResizeObserver(function () { window.requestAnimationFrame(resized); }).observe(root); }
  send({id: 1, method: "ui/initialize", params: {
    appInfo: {name: "Taskly knight", version: "1.0.0"}, appCapabilities: {}, protocolVersion: "2026-01-26"}});
})();
</script></body></html>
"""
