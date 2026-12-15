"""AdFilm AI — product brief to cinematic ad campaign package.

The directing/scripting layer for open text-to-video backends
(Wan 2.2, LTX via ComfyUI, hosted APIs). Pure Python stdlib.
"""

from .planner import Brief, plan_campaign

__version__ = "0.1.0"
__all__ = ["Brief", "plan_campaign", "__version__"]
