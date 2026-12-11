"""The knight as an MCP App (SEP-1865): a self-contained view an app like Claude or Duet shows beside the answer
of get_game, plan_day and close_day: the knight at his campfire, the level and verdict, the quests and the bosses.

Spec: ui:// resource, mimeType text/html;profile=mcp-app, tool _meta.ui.resourceUri. The view (knight_card.html)
posts ui/initialize to its host, then ui/notifications/initialized, and gets ui/notifications/tool-result.
It reports its height with ui/notifications/size-changed (a host keeps the frame at a default height
otherwise: Duet showed only the top 100px), and takes the theme from hostContext, else the device's.
It paints its whole background itself: what's behind a frame is the host's choice (white in Duet's dark chat).

The knight is the page's (frontend/src/knightWorld.ts), built with three into one script, card/knight.js in the
static folder (vite.card.config.ts), and put inside the HTML: hosts run a view's inline scripts but load nothing
for it. Until it runs, and without it (no build, no WebGL), the view draws a simple knight of its own.
"""

from pathlib import Path

KNIGHT_URI = "ui://taskly/knight.html"
KNIGHT_MIME = "text/html;profile=mcp-app"
# No outside domains at all: the view draws everything itself.
KNIGHT_META = {"ui": {"csp": {"connectDomains": [], "resourceDomains": [], "frameDomains": [], "baseUriDomains": []},
                      "prefersBorder": False}}
CARD_TOOL_META = {"ui": {"resourceUri": KNIGHT_URI}, "ui/resourceUri": KNIGHT_URI}

_CARD = Path(__file__).with_name("knight_card.html")


def knight_html(static_dir: str | Path) -> str:
    html = _CARD.read_text(encoding="utf-8")
    try:
        script = (Path(static_dir) / "card" / "knight.js").read_text(encoding="utf-8")
    except OSError:
        return html
    # In an inline script these end it or hide its end. In JavaScript both can only stand in text, where \/ is / and \! is !.
    script = script.replace("</script", "<\\/script").replace("<!--", "<\\!--")
    head, tail = html.rsplit("</body>", 1)
    return f"{head}<script>{script}</script>\n</body>{tail}"
