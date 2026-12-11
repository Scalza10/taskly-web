"""The knight as an MCP App (SEP-1865): a self-contained view Claude can show beside get_game's answer.

Spec: ui:// resource, mimeType text/html;profile=mcp-app, tool _meta.ui.resourceUri. The view posts
ui/initialize to its host, then ui/notifications/initialized, and gets ui/notifications/tool-result.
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
  html, body { margin: 0; background: transparent; font-family: system-ui, sans-serif; color: #4a3b2a; }
  figure { margin: 0; padding: 8px; text-align: center; }
  canvas { width: 100%; max-width: 360px; height: auto; border-radius: 12px; background: #fbf3e4; }
  figcaption { margin-top: 6px; font-size: 15px; }
</style></head>
<body><figure><canvas id="c" width="360" height="200" role="img" aria-label="Your knight at camp"></canvas>
<figcaption id="cap">Waiting for your knight...</figcaption></figure>
<script>
(function () {
  var canvas = document.getElementById("c"), ctx = canvas.getContext("2d"), cap = document.getElementById("cap");
  var calm = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var ARMOR = {leather: "#a9744a", chain: "#9aa3a8", scale: "#6f8f8a", plate: "#c3c9d1", gilded: "#d9a93c"};
  var VERDICT = {cleared: "Cleared \\u2705", open: "In progress", rested: "Rested \\ud83d\\udd25"};
  var state = null, tick = 0, timer = null;

  function rect(x, y, w, h, c) { ctx.fillStyle = c; ctx.fillRect(x, y, w, h); }
  function circle(x, y, r, c) { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.fill(); }

  function draw() {
    var knight = (state && state.knight) || {}, pose = knight.pose || "idle", props = (knight.props || []).length;
    var armor = ARMOR[knight.armor] || ARMOR.leather;
    ctx.clearRect(0, 0, 360, 200);
    rect(0, 0, 360, 200, "#fbf3e4");
    rect(0, 150, 360, 50, "#c9a878");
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
      rect(kx - 12, 114 + lift, 10, 36, "#5b4a3a"); rect(kx + 2, 114 + lift, 10, 36, "#5b4a3a");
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

  window.addEventListener("message", function (event) {
    var m = event.data;
    if (!m || m.jsonrpc !== "2.0") { return; }
    if (m.method === "ui/notifications/tool-result") { show(m.params); }
    else if (m.method === "ui/resource-teardown" && m.id !== undefined) { send({id: m.id, result: {}}); }
    else if (m.id === 1 && m.result) { send({method: "ui/notifications/initialized", params: {}}); }
  });

  describe();
  send({id: 1, method: "ui/initialize", params: {
    appInfo: {name: "Taskly knight", version: "1.0.0"}, appCapabilities: {}, protocolVersion: "2026-01-26"}});
})();
</script></body></html>
"""
