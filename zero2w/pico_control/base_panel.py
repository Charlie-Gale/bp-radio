# base_panel.py – Abstract base class for all feature panels
#
# Every panel is a tk.Frame subclass that knows how to:
#   • build its own widgets (build())
#   • handle incoming serial frames (on_frame())
#   • clean up when the tab is destroyed (destroy())
#
# To add a new feature panel:
#   1. Create a new file, e.g.  panels/my_feature.py
#   2. Subclass BasePanel
#   3. Override build() to lay out widgets
#   4. Override on_frame() to react to serial replies
#   5. Import and register it in app.py's PANEL_REGISTRY

import tkinter as tk
from pico_control import theme


class BasePanel(tk.Frame):
    #: Short name shown on the notebook tab
    TAB_LABEL: str = "Panel"

    def __init__(self, parent, link, **kw):
        """
        Parameters
        ----------
        parent : tk widget
            The ttk.Notebook (or any container) this panel lives in.
        link : serial_link.SerialLink
            Shared serial link instance.
        """
        super().__init__(parent, bg=theme.BG2, **kw)
        self.link = link
        self.build()

    def build(self):
        """Override to populate widgets.  Called once during __init__."""
        pass

    def on_frame(self, frame: dict):
        """Override to react to parsed serial frames from the Pico.

        Called on the GUI thread by the main application poll loop.
        *frame* is a dict as returned by serial_link._parse_frame().
        """
        pass

    def on_connect(self):
        """Called when a serial connection is established.

        Override to send initial queries, enable buttons, etc.
        """
        pass

    def on_disconnect(self):
        """Called when the serial connection drops.

        Override to grey out controls, reset readouts, etc.
        """
        pass
