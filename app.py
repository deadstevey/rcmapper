"""
app.py  (v2) — Boxer → Xbox One Mapper
Key changes: output thread at 250Hz, wiggle-to-bind, latency monitor, high-res timer
"""

from __future__ import annotations
import json, threading, time, tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from typing import Optional
import pygame

_CONFIG_DIR  = Path.home() / ".rc_mapper"
_LAST_PROFILE = _CONFIG_DIR / "last_profile.txt"

def _save_last_profile_path(path: str) -> None:
    try:
        _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        _LAST_PROFILE.write_text(str(path), encoding="utf-8")
    except Exception:
        pass

def _load_last_profile_path() -> Optional[str]:
    try:
        p = _LAST_PROFILE.read_text(encoding="utf-8").strip()
        return p if p and Path(p).exists() else None
    except Exception:
        return None

from boxer import (
    BoxerReader, ChannelConfig, DeviceInfo, Frame,
    WiggleDetector, LatencyMonitor, AxisBehaviourSampler,
    CONTROLLER_PROFILES, TYPE_DEADZONE,
    scan_devices, make_default_channels, import_channel_names_from_file,
    apply_deadzone, get_switch_position,
    CHANNEL_TYPES, SWITCH_POSITIONS,
)
from emitter import (
    XboxEmitter, PS5Emitter, NullEmitter, build_emitter,
    ControllerState, ControllerLayout, XBOX_LAYOUT, PS5_LAYOUT,
    LAYOUTS as EMITTER_LAYOUTS, get_layout,
)

# ── Theme ─────────────────────────────────────────────────────────
BG="#111318"; BG2="#1c1f27"; BG3="#252933"; BG4="#2e3340"; BORDER="#3a3f4e"
ACC="#00b4d8"; ACC2="#0077a8"; TEXT="#e8eaf0"; DIM="#6b7280"
GREEN="#22c55e"; RED="#ef4444"; AMBER="#f59e0b"; PURPLE="#a78bfa"
FN=("Segoe UI",10); FNB=("Segoe UI",10,"bold"); FNH=("Segoe UI",15,"bold")
FNS=("Segoe UI",9); FNM=("Courier New",9)
CHANNEL_TYPE_COLOURS={
    "Stick Axis":ACC,"Throttle":GREEN,"2-Pos Switch":AMBER,"3-Pos Switch":AMBER,
    "Pot / Dial":PURPLE,"Button":"#f87171","Aux":DIM,"Unset":BORDER,
}

def _style():
    s=ttk.Style(); s.theme_use("clam")
    s.configure("TNotebook",background=BG,borderwidth=0)
    s.configure("TNotebook.Tab",background=BG3,foreground=DIM,font=FN,padding=(16,7))
    s.map("TNotebook.Tab",background=[("selected",BG2)],foreground=[("selected",ACC)])
    s.configure("TCombobox",fieldbackground=BG3,background=BG3,foreground=TEXT,
                arrowcolor=TEXT,selectbackground=BG4,selectforeground=TEXT)
    s.map("TCombobox",fieldbackground=[("readonly",BG3)],foreground=[("readonly",TEXT)])
    s.configure("TScrollbar",background=BG3,troughcolor=BG2,arrowcolor=DIM)
    s.configure("Horizontal.TScale",background=BG2,troughcolor=BG3)

def mkbtn(p,text,cmd,bg=BG3,fg=TEXT,font=FN,**kw):
    return tk.Button(p,text=text,command=cmd,bg=bg,fg=fg,font=font,
                     relief="flat",cursor="hand2",padx=12,pady=5,
                     activebackground=BG4,activeforeground=TEXT,**kw)

class Tooltip:
    def __init__(self,widget,text):
        self._w=self._job=None; self._widget=widget; self._text=text
        widget.bind("<Enter>",self._enter); widget.bind("<Leave>",self._leave)
    def _enter(self,_=None):
        if self._job: self._widget.after_cancel(self._job)
        self._job=self._widget.after(500,self._show)
    def _leave(self,_=None):
        if self._job: self._widget.after_cancel(self._job); self._job=None
        self._job=self._widget.after(80,self._hide)
    def _show(self):
        self._job=None
        if self._w: return
        try:
            x=self._widget.winfo_rootx()+16
            y=self._widget.winfo_rooty()+self._widget.winfo_height()+4
            self._w=tk.Toplevel(self._widget); self._w.wm_overrideredirect(True)
            self._w.wm_geometry(f"+{x}+{y}"); self._w.bind("<Leave>",self._leave)
            tk.Label(self._w,text=self._text,bg="#1a1a00",fg=ACC,font=FNS,
                     relief="flat",padx=8,pady=4,wraplength=300,justify="left").pack()
        except Exception: self._w=None
    def _hide(self):
        self._job=None
        if self._w:
            try: self._w.destroy()
            except Exception: pass
            self._w=None

# ── Xbox diagram ──────────────────────────────────────────────────
class XboxDiagram(tk.Canvas):
    W,H=500,310; LS_CX,LS_CY=148,175; RS_CX,RS_CY=285,215; STICK_RANGE=26
    SLOT_TAG={
        "Left Stick X":"ls_x","Left Stick Y":"ls_y",
        "Right Stick X":"rs_x","Right Stick Y":"rs_y",
        "Left Trigger":"lt","Right Trigger":"rt",
        "Left Bumper":"lb","Right Bumper":"rb",
        "Button A":"btn_a","Button B":"btn_b","Button X":"btn_x","Button Y":"btn_y",
        "Start":"btn_start","Back":"btn_back",
        "DPad Up":"dp_u","DPad Down":"dp_d","DPad Left":"dp_l","DPad Right":"dp_r",
    }
    STICK_WELL_SLOTS={
        "ls_well":("Left Stick X","Left Stick Y"),
        "rs_well":("Right Stick X","Right Stick Y"),
    }
    BASE={
        "body":"#1a1c24","grip_l":"#13141a","grip_r":"#13141a",
        "lt":"#2a2d3a","rt":"#2a2d3a","lb":"#252835","rb":"#252835",
        "ls_well":"#0d0e12","rs_well":"#0d0e12",
        "ls_dot":"#2e3340","rs_dot":"#2e3340",
        "ls_x":"#2e3340","ls_y":"#2e3340","rs_x":"#2e3340","rs_y":"#2e3340",
        "dp_bg":"#1e2028","dp_u":"#2a2d3a","dp_d":"#2a2d3a","dp_l":"#2a2d3a","dp_r":"#2a2d3a",
        "btn_a":"#1a3d22","btn_b":"#3d1a1a","btn_x":"#1a2a4a","btn_y":"#3d3400",
        "btn_start":"#252835","btn_back":"#252835","guide":"#1e2028",
    }

    def __init__(self,parent,**kw):
        super().__init__(parent,width=self.W,height=self.H,bg=BG2,highlightthickness=0,**kw)
        self._slot_cb=None; self._hl_tag=None; self._ls_dot=self._rs_dot=None
        self._draw(); self.bind("<Button-1>",self._on_click)

    def _rr(self,x,y,w,h,r=10,tag="",fill=BG3):
        self.create_rectangle(x+r,y,x+w-r,y+h,fill=fill,outline=fill,tags=tag)
        self.create_rectangle(x,y+r,x+w,y+h-r,fill=fill,outline=fill,tags=tag)
        for ax,ay,st in [(x,y,90),(x+w-2*r,y,0),(x,y+h-2*r,180),(x+w-2*r,y+h-2*r,270)]:
            self.create_arc(ax,ay,ax+2*r,ay+2*r,start=st,extent=90,fill=fill,outline=fill,tags=tag)

    def _circ(self,cx,cy,r,tag="",fill=BG3,text="",tfill=TEXT):
        self.create_oval(cx-r,cy-r,cx+r,cy+r,fill=fill,outline=BORDER,width=1,tags=tag)
        if text: self.create_text(cx,cy,text=text,fill=tfill,font=("Segoe UI",8,"bold"),tags=tag)

    def _draw(self):
        self._rr(30,55,440,210,r=50,tag="body",fill=self.BASE["body"])
        self._rr(30,175,160,120,r=30,tag="grip_l",fill=self.BASE["grip_l"])
        self._rr(310,175,160,120,r=30,tag="grip_r",fill=self.BASE["grip_r"])
        self._rr(42,30,110,36,r=14,tag="lt",fill=self.BASE["lt"])
        self.create_text(97,48,text="LT",fill=DIM,font=FNS,tags="lt")
        self._rr(348,30,110,36,r=14,tag="rt",fill=self.BASE["rt"])
        self.create_text(403,48,text="RT",fill=DIM,font=FNS,tags="rt")
        self._rr(50,68,100,22,r=8,tag="lb",fill=self.BASE["lb"])
        self.create_text(100,79,text="LB",fill=DIM,font=FNS,tags="lb")
        self._rr(350,68,100,22,r=8,tag="rb",fill=self.BASE["rb"])
        self.create_text(400,79,text="RB",fill=DIM,font=FNS,tags="rb")
        # Left well
        self.create_oval(self.LS_CX-36,self.LS_CY-36,self.LS_CX+36,self.LS_CY+36,
                         fill=self.BASE["ls_well"],outline=BORDER,width=1,tags="ls_well")
        self.create_text(self.LS_CX-14,self.LS_CY,text="X",fill="#3a3f50",font=("Segoe UI",7),tags="ls_well")
        self.create_text(self.LS_CX+14,self.LS_CY,text="Y",fill="#3a3f50",font=("Segoe UI",7),tags="ls_well")
        self._ls_dot=self.create_oval(self.LS_CX-18,self.LS_CY-18,self.LS_CX+18,self.LS_CY+18,
                                       fill=self.BASE["ls_dot"],outline="#444",width=1,tags="ls_dot")
        self.create_text(self.LS_CX,self.LS_CY,text="L",fill=DIM,font=FNS,tags="ls_dot")
        # Right well
        self.create_oval(self.RS_CX-36,self.RS_CY-36,self.RS_CX+36,self.RS_CY+36,
                         fill=self.BASE["rs_well"],outline=BORDER,width=1,tags="rs_well")
        self.create_text(self.RS_CX-14,self.RS_CY,text="X",fill="#3a3f50",font=("Segoe UI",7),tags="rs_well")
        self.create_text(self.RS_CX+14,self.RS_CY,text="Y",fill="#3a3f50",font=("Segoe UI",7),tags="rs_well")
        self._rs_dot=self.create_oval(self.RS_CX-18,self.RS_CY-18,self.RS_CX+18,self.RS_CY+18,
                                       fill=self.BASE["rs_dot"],outline="#444",width=1,tags="rs_dot")
        self.create_text(self.RS_CX,self.RS_CY,text="R",fill=DIM,font=FNS,tags="rs_dot")
        # Dpad
        dp_cx,dp_cy=215,205
        self._rr(dp_cx-38,dp_cy-12,76,24,r=4,tag="dp_bg",fill=self.BASE["dp_bg"])
        self._rr(dp_cx-12,dp_cy-38,24,76,r=4,tag="dp_bg",fill=self.BASE["dp_bg"])
        for tag,ddx,ddy,t in [("dp_u",0,-20,"▲"),("dp_d",0,20,"▼"),("dp_l",-20,0,"◀"),("dp_r",20,0,"▶")]:
            self.create_text(dp_cx+ddx,dp_cy+ddy,text=t,fill=DIM,font=("Segoe UI",8),tags=tag)
        for tag,cx,cy,fill,t in [("btn_a",385,175,self.BASE["btn_a"],"A"),
                                   ("btn_b",408,152,self.BASE["btn_b"],"B"),
                                   ("btn_x",362,152,self.BASE["btn_x"],"X"),
                                   ("btn_y",385,129,self.BASE["btn_y"],"Y")]:
            self._circ(cx,cy,16,tag=tag,fill=fill,text=t,tfill="#aaa")
        self._circ(295,152,11,tag="btn_start",fill=self.BASE["btn_start"])
        self.create_text(295,152,text="≡",fill=DIM,font=("Segoe UI",10),tags="btn_start")
        self._circ(205,152,11,tag="btn_back",fill=self.BASE["btn_back"])
        self.create_text(205,152,text="⧉",fill=DIM,font=("Segoe UI",9),tags="btn_back")
        self._circ(250,140,16,tag="guide",fill=self.BASE["guide"])
        self.create_rectangle(42,30,42,66,fill="",outline="",tags="lt_fill")
        self.create_rectangle(348,30,348,66,fill="",outline="",tags="rt_fill")

    def set_state(self,state:ControllerState)->None:
        a,b=state.axes,state.buttons
        lx=a.get("Left Stick X",0.)*self.STICK_RANGE; ly=a.get("Left Stick Y",0.)*self.STICK_RANGE
        self.coords(self._ls_dot,self.LS_CX+lx-18,self.LS_CY+ly-18,self.LS_CX+lx+18,self.LS_CY+ly+18)
        rx=a.get("Right Stick X",0.)*self.STICK_RANGE; ry=a.get("Right Stick Y",0.)*self.STICK_RANGE
        self.coords(self._rs_dot,self.RS_CX+rx-18,self.RS_CY+ry-18,self.RS_CX+rx+18,self.RS_CY+ry+18)
        lt=max(0.,min(1.,a.get("Left Trigger",0.))); rt=max(0.,min(1.,a.get("Right Trigger",0.)))
        lw=max(0,int(110*lt)); rw=max(0,int(110*rt))
        self.coords("lt_fill",42,30,42+lw,66); self.itemconfig("lt_fill",fill=ACC2 if lw>0 else "")
        self.coords("rt_fill",348,30,348+rw,66); self.itemconfig("rt_fill",fill=ACC2 if rw>0 else "")
        BTN_ACTIVE={"btn_a":"#22c55e","btn_b":"#ef4444","btn_x":"#3b82f6","btn_y":"#eab308",
                    "btn_start":ACC,"btn_back":ACC,"dp_u":ACC,"dp_d":ACC,"dp_l":ACC,"dp_r":ACC,"lb":ACC,"rb":ACC}
        BTN_SLOT={"btn_a":"Button A","btn_b":"Button B","btn_x":"Button X","btn_y":"Button Y",
                  "btn_start":"Start","btn_back":"Back","dp_u":"DPad Up","dp_d":"DPad Down",
                  "dp_l":"DPad Left","dp_r":"DPad Right","lb":"Left Bumper","rb":"Right Bumper"}
        for tag,slot in BTN_SLOT.items():
            if tag!=self._hl_tag:
                self._fill(tag,BTN_ACTIVE.get(tag,ACC) if b.get(slot) else self.BASE.get(tag,BG3))
        for tag,val in [("lt",lt),("rt",rt)]:
            if tag!=self._hl_tag:
                col = self._lerp(self.BASE[tag], ACC, val) if val > 0.01 else self.BASE[tag]
                self._fill(tag, col)

    def highlight_slot(self,slot:str)->None:
        self.clear_highlight()
        tag=self.SLOT_TAG.get(slot)
        if tag: self._hl_tag=tag; self._fill(tag,ACC)

    def clear_highlight(self)->None:
        if self._hl_tag:
            self._fill(self._hl_tag,self.BASE.get(self._hl_tag,BG3)); self._hl_tag=None

    def on_slot_click(self,cb)->None: self._slot_cb=cb

    def _on_click(self,event)->None:
        if not self._slot_cb: return
        items=self.find_overlapping(event.x-3,event.y-3,event.x+3,event.y+3)
        for item in reversed(items):
            tags=self.gettags(item)
            for wt,(sx,sy) in self.STICK_WELL_SLOTS.items():
                if wt in tags:
                    c=self._ask_axis(sx,sy)
                    if c: self._slot_cb(c)
                    return
            for slot,tag in self.SLOT_TAG.items():
                if tag in tags: self._slot_cb(slot); return

    def _ask_axis(self,sx,sy)->Optional[str]:
        dlg=tk.Toplevel(self); dlg.title("Which axis?"); dlg.configure(bg=BG2)
        dlg.resizable(False,False); dlg.grab_set()
        stick="Left" if "Left" in sx else "Right"
        tk.Label(dlg,text=f"{stick} stick — which axis?",fg=TEXT,bg=BG2,font=FN,pady=12,padx=20).pack()
        result=[None]
        def _pick(s): result[0]=s; dlg.destroy()
        row=tk.Frame(dlg,bg=BG2,pady=10); row.pack()
        mkbtn(row,"X  (left/right)",lambda:_pick(sx),bg=BG3).pack(side="left",padx=8)
        mkbtn(row,"Y  (up/down)",lambda:_pick(sy),bg=BG3).pack(side="left",padx=8)
        mkbtn(row,"Cancel",dlg.destroy,bg=RED).pack(side="left",padx=8)
        self.wait_window(dlg); return result[0]

    def _fill(self,tag,colour):
        for item in self.find_withtag(tag):
            if self.type(item) in ("oval","rectangle","arc"): self.itemconfig(item,fill=colour)

    @staticmethod
    def _lerp(h1,h2,t):
        t=max(0.,min(1.,t))
        r1,g1,b1=int(h1[1:3],16),int(h1[3:5],16),int(h1[5:7],16)
        r2,g2,b2=int(h2[1:3],16),int(h2[3:5],16),int(h2[5:7],16)
        return f"#{int(r1+(r2-r1)*t):02x}{int(g1+(g2-g1)*t):02x}{int(b1+(b2-b1)*t):02x}"


# ── PS5 diagram ───────────────────────────────────────────────────

class PS5Diagram(tk.Canvas):
    """PS5 DualSense controller schematic — same interface as XboxDiagram."""

    W, H   = 500, 310
    LS_CX, LS_CY = 140, 185
    RS_CX, RS_CY = 295, 215
    STICK_RANGE   = 26

    SLOT_TAG = {
        "Left Stick X":  "ls_x",  "Left Stick Y":  "ls_y",
        "Right Stick X": "rs_x",  "Right Stick Y": "rs_y",
        "L2": "l2",  "R2": "r2",
        "L1": "l1",  "R1": "r1",
        "Cross":    "cross",   "Circle":   "circle",
        "Square":   "square",  "Triangle": "tri",
        "Options":  "options", "Create":   "create",
        "DPad Up":    "dp_u", "DPad Down":  "dp_d",
        "DPad Left":  "dp_l", "DPad Right": "dp_r",
    }
    STICK_WELL_SLOTS = {
        "ls_well": ("Left Stick X", "Left Stick Y"),
        "rs_well": ("Right Stick X", "Right Stick Y"),
    }
    BASE = {
        "body":  "#1a1c2e", "grip_l": "#13142a", "grip_r": "#13142a",
        "l2":    "#2a2d3a", "r2":     "#2a2d3a",
        "l1":    "#252835", "r1":     "#252835",
        "ls_well":"#0d0e12","rs_well":"#0d0e12",
        "ls_dot":"#2e3340", "rs_dot": "#2e3340",
        "ls_x":  "#2e3340", "ls_y":   "#2e3340",
        "rs_x":  "#2e3340", "rs_y":   "#2e3340",
        "dp_bg": "#1e2028",
        "dp_u":  "#2a2d3a", "dp_d": "#2a2d3a",
        "dp_l":  "#2a2d3a", "dp_r": "#2a2d3a",
        "cross":  "#1a2a4a", "circle":  "#3d1a1a",
        "square": "#3d1a3a", "tri":     "#1a3d22",
        "options":"#252835", "create":  "#252835",
        "guide":  "#1e2028",
    }

    def __init__(self, parent, **kw):
        super().__init__(parent, width=self.W, height=self.H,
                         bg=BG2, highlightthickness=0, **kw)
        self._slot_cb = None
        self._hl_tag  = None
        self._ls_dot  = self._rs_dot = None
        self._draw()
        self.bind("<Button-1>", self._on_click)

    def _rr(self, x, y, w, h, r=10, tag="", fill=BG3):
        self.create_rectangle(x+r, y, x+w-r, y+h, fill=fill, outline=fill, tags=tag)
        self.create_rectangle(x, y+r, x+w, y+h-r, fill=fill, outline=fill, tags=tag)
        for ax, ay, st in [(x,y,90),(x+w-2*r,y,0),(x,y+h-2*r,180),(x+w-2*r,y+h-2*r,270)]:
            self.create_arc(ax, ay, ax+2*r, ay+2*r,
                            start=st, extent=90, fill=fill, outline=fill, tags=tag)

    def _circ(self, cx, cy, r, tag="", fill=BG3, text="", tfill=TEXT):
        self.create_oval(cx-r, cy-r, cx+r, cy+r,
                         fill=fill, outline=BORDER, width=1, tags=tag)
        if text:
            self.create_text(cx, cy, text=text, fill=tfill,
                             font=("Segoe UI", 8, "bold"), tags=tag)

    def _draw(self):
        # Body
        self._rr(30, 60, 440, 205, r=50, tag="body",   fill=self.BASE["body"])
        self._rr(30, 180, 155, 115, r=30, tag="grip_l", fill=self.BASE["grip_l"])
        self._rr(315, 180, 155, 115, r=30, tag="grip_r", fill=self.BASE["grip_r"])

        # L2 / R2
        self._rr(40, 30, 115, 38, r=14, tag="l2", fill=self.BASE["l2"])
        self.create_text(97, 49, text="L2", fill=DIM, font=FNS, tags="l2")
        self._rr(345, 30, 115, 38, r=14, tag="r2", fill=self.BASE["r2"])
        self.create_text(403, 49, text="R2", fill=DIM, font=FNS, tags="r2")

        # L1 / R1
        self._rr(48, 70, 100, 22, r=8, tag="l1", fill=self.BASE["l1"])
        self.create_text(98, 81, text="L1", fill=DIM, font=FNS, tags="l1")
        self._rr(352, 70, 100, 22, r=8, tag="r1", fill=self.BASE["r1"])
        self.create_text(402, 81, text="R1", fill=DIM, font=FNS, tags="r1")

        # Left stick well + dot
        self.create_oval(self.LS_CX-36, self.LS_CY-36, self.LS_CX+36, self.LS_CY+36,
                         fill=self.BASE["ls_well"], outline=BORDER, width=1, tags="ls_well")
        self.create_text(self.LS_CX-14, self.LS_CY, text="X",
                         fill="#3a3f50", font=("Segoe UI", 7), tags="ls_well")
        self.create_text(self.LS_CX+14, self.LS_CY, text="Y",
                         fill="#3a3f50", font=("Segoe UI", 7), tags="ls_well")
        self._ls_dot = self.create_oval(
            self.LS_CX-18, self.LS_CY-18, self.LS_CX+18, self.LS_CY+18,
            fill=self.BASE["ls_dot"], outline="#444", width=1, tags="ls_dot")
        self.create_text(self.LS_CX, self.LS_CY, text="L",
                         fill=DIM, font=FNS, tags="ls_dot")

        # Right stick well + dot
        self.create_oval(self.RS_CX-36, self.RS_CY-36, self.RS_CX+36, self.RS_CY+36,
                         fill=self.BASE["rs_well"], outline=BORDER, width=1, tags="rs_well")
        self.create_text(self.RS_CX-14, self.RS_CY, text="X",
                         fill="#3a3f50", font=("Segoe UI", 7), tags="rs_well")
        self.create_text(self.RS_CX+14, self.RS_CY, text="Y",
                         fill="#3a3f50", font=("Segoe UI", 7), tags="rs_well")
        self._rs_dot = self.create_oval(
            self.RS_CX-18, self.RS_CY-18, self.RS_CX+18, self.RS_CY+18,
            fill=self.BASE["rs_dot"], outline="#444", width=1, tags="rs_dot")
        self.create_text(self.RS_CX, self.RS_CY, text="R",
                         fill=DIM, font=FNS, tags="rs_dot")

        # D-pad
        dp_cx, dp_cy = 192, 208
        self._rr(dp_cx-38, dp_cy-12, 76, 24, r=4, tag="dp_bg", fill=self.BASE["dp_bg"])
        self._rr(dp_cx-12, dp_cy-38, 24, 76, r=4, tag="dp_bg", fill=self.BASE["dp_bg"])
        for tag, ddx, ddy, t in [("dp_u",0,-20,"▲"),("dp_d",0,20,"▼"),
                                   ("dp_l",-20,0,"◀"),("dp_r",20,0,"▶")]:
            self.create_text(dp_cx+ddx, dp_cy+ddy, text=t,
                             fill=DIM, font=("Segoe UI", 8), tags=tag)

        # Face buttons — PS colours (muted dark)
        for tag, cx, cy, fill, t in [
            ("cross",  390, 178, self.BASE["cross"],  "✕"),
            ("circle", 412, 155, self.BASE["circle"], "○"),
            ("square", 368, 155, self.BASE["square"], "□"),
            ("tri",    390, 132, self.BASE["tri"],    "△"),
        ]:
            self._circ(cx, cy, 16, tag=tag, fill=fill, text=t, tfill="#ccc")

        # Options / Create
        self._circ(300, 148, 11, tag="options", fill=self.BASE["options"])
        self.create_text(300, 148, text="≡", fill=DIM,
                         font=("Segoe UI", 10), tags="options")
        self._circ(205, 148, 11, tag="create", fill=self.BASE["create"])
        self.create_text(205, 148, text="+", fill=DIM,
                         font=("Segoe UI", 10, "bold"), tags="create")

        # PS button (centre, decorative)
        self._circ(252, 138, 16, tag="guide", fill=self.BASE["guide"])

        # Trigger fill bars
        self.create_rectangle(40, 30, 40, 68,  fill="", outline="", tags="l2_fill")
        self.create_rectangle(345, 30, 345, 68, fill="", outline="", tags="r2_fill")

    def set_state(self, state: ControllerState) -> None:
        a, b = state.axes, state.buttons
        lx = a.get("Left Stick X", 0.) * self.STICK_RANGE
        ly = a.get("Left Stick Y", 0.) * self.STICK_RANGE
        self.coords(self._ls_dot,
                    self.LS_CX+lx-18, self.LS_CY+ly-18,
                    self.LS_CX+lx+18, self.LS_CY+ly+18)
        rx = a.get("Right Stick X", 0.) * self.STICK_RANGE
        ry = a.get("Right Stick Y", 0.) * self.STICK_RANGE
        self.coords(self._rs_dot,
                    self.RS_CX+rx-18, self.RS_CY+ry-18,
                    self.RS_CX+rx+18, self.RS_CY+ry+18)
        l2 = max(0., min(1., a.get("L2", 0.)))
        r2 = max(0., min(1., a.get("R2", 0.)))
        lw2 = max(0, int(115*l2)); rw2 = max(0, int(115*r2))
        self.coords("l2_fill", 40,  30, 40  + lw2, 68); self.itemconfig("l2_fill", fill=ACC2 if lw2>0 else "")
        self.coords("r2_fill", 345, 30, 345 + rw2, 68); self.itemconfig("r2_fill", fill=ACC2 if rw2>0 else "")

        BTN_ACTIVE = {
            "cross":"#3b82f6", "circle":"#ef4444",
            "square":"#a855f7","tri":"#22c55e",
            "options":ACC,"create":ACC,
            "dp_u":ACC,"dp_d":ACC,"dp_l":ACC,"dp_r":ACC,
            "l1":ACC,"r1":ACC,
        }
        BTN_SLOT = {
            "cross":"Cross","circle":"Circle","square":"Square","tri":"Triangle",
            "options":"Options","create":"Create",
            "dp_u":"DPad Up","dp_d":"DPad Down","dp_l":"DPad Left","dp_r":"DPad Right",
            "l1":"L1","r1":"R1",
        }
        for tag, slot in BTN_SLOT.items():
            if tag != self._hl_tag:
                col = BTN_ACTIVE.get(tag, ACC) if b.get(slot) else self.BASE.get(tag, BG3)
                self._fill(tag, col)
        for tag, val in [("l2", l2), ("r2", r2)]:
            if tag != self._hl_tag:
                col = self._lerp(self.BASE[tag], ACC, val) if val > 0.01 else self.BASE[tag]
                self._fill(tag, col)

    def highlight_slot(self, slot: str) -> None:
        self.clear_highlight()
        tag = self.SLOT_TAG.get(slot)
        if tag:
            self._hl_tag = tag
            self._fill(tag, ACC)

    def clear_highlight(self) -> None:
        if self._hl_tag:
            self._fill(self._hl_tag, self.BASE.get(self._hl_tag, BG3))
            self._hl_tag = None

    def on_slot_click(self, cb) -> None:
        self._slot_cb = cb

    def _on_click(self, event) -> None:
        if not self._slot_cb: return
        items = self.find_overlapping(event.x-3, event.y-3, event.x+3, event.y+3)
        for item in reversed(items):
            tags = self.gettags(item)
            for wt, (sx, sy) in self.STICK_WELL_SLOTS.items():
                if wt in tags:
                    c = self._ask_axis(sx, sy)
                    if c: self._slot_cb(c)
                    return
            for slot, tag in self.SLOT_TAG.items():
                if tag in tags:
                    self._slot_cb(slot)
                    return

    def _ask_axis(self, sx, sy) -> Optional[str]:
        dlg = tk.Toplevel(self); dlg.title("Which axis?")
        dlg.configure(bg=BG2); dlg.resizable(False, False); dlg.grab_set()
        stick = "Left" if "Left" in sx else "Right"
        tk.Label(dlg, text=f"{stick} stick — which axis?",
                 fg=TEXT, bg=BG2, font=FN, pady=12, padx=20).pack()
        result = [None]
        def _pick(s): result[0] = s; dlg.destroy()
        row = tk.Frame(dlg, bg=BG2, pady=10); row.pack()
        mkbtn(row, "X  (left/right)", lambda: _pick(sx), bg=BG3).pack(side="left", padx=8)
        mkbtn(row, "Y  (up/down)",    lambda: _pick(sy), bg=BG3).pack(side="left", padx=8)
        mkbtn(row, "Cancel", dlg.destroy, bg=RED).pack(side="left", padx=8)
        self.wait_window(dlg); return result[0]

    def _fill(self, tag, colour):
        for item in self.find_withtag(tag):
            if self.type(item) in ("oval", "rectangle", "arc"):
                self.itemconfig(item, fill=colour)

    @staticmethod
    def _lerp(h1, h2, t):
        t = max(0., min(1., t))
        r1,g1,b1 = int(h1[1:3],16),int(h1[3:5],16),int(h1[5:7],16)
        r2,g2,b2 = int(h2[1:3],16),int(h2[3:5],16),int(h2[5:7],16)
        return f"#{int(r1+(r2-r1)*t):02x}{int(g1+(g2-g1)*t):02x}{int(b1+(b2-b1)*t):02x}"


# ── Profile ───────────────────────────────────────────────────────
class Profile:
    def __init__(self, device_name="", channels=None, mapping=None, layout_key="xbox"):
        self.device_name = device_name
        self.channels:   list[ChannelConfig] = channels or []
        self.mapping:    dict[str, dict]     = mapping  or {}
        self.layout_key: str                 = layout_key

    def save(self, path):
        with open(path, "w") as f:
            json.dump({
                "device_name": self.device_name,
                "layout_key":  self.layout_key,
                "channels":    [c.to_dict() for c in self.channels],
                "mapping":     self.mapping,
            }, f, indent=2)

    @classmethod
    def load(cls, path):
        with open(path) as f:
            data = json.load(f)
        return cls(
            device_name = data.get("device_name", ""),
            layout_key  = data.get("layout_key", "xbox"),
            channels    = [ChannelConfig.from_dict(d) for d in data.get("channels", [])],
            mapping     = data.get("mapping", {}),
        )


# ── Mapping logic ─────────────────────────────────────────────────
def build_controller_state(frame: Frame, channels: list[ChannelConfig],
                           mapping: dict, layout: ControllerLayout,
                           switches_inverted: bool = True) -> ControllerState:
    state     = ControllerState(layout)
    all_slots = state.all_slots()

    lk: dict[str, tuple[float, ChannelConfig]] = {}
    for ch in channels:
        if ch.source_type == "axis" and ch.source_index < len(frame.axes):
            raw = frame.axes[ch.source_index]
        elif ch.source_type == "button" and ch.source_index < len(frame.buttons):
            raw = 1.0 if frame.buttons[ch.source_index] else 0.0
        else:
            raw = 0.0
        if ch.invert:
            raw = -raw
        lk[ch.name] = (raw, ch)

    for slot, entry in mapping.items():
        if slot not in all_slots: continue
        ch_name = entry.get("channel_name", "")
        if ch_name not in lk: continue
        raw, ch = lk[ch_name]
        if ch.channel_type in ("2-Pos Switch", "3-Pos Switch"):
            tpos = entry.get("switch_pos")
            if tpos:
                actual = get_switch_position(raw, ch.channel_type, switches_inverted)
                val = entry.get("value", 1.0) if actual == tpos else 0.0
                state.set(slot, val)
        else:
            val = apply_deadzone(raw, ch.deadzone)
            if slot in layout.triggers:
                if ch.channel_type == "Throttle":
                    # Throttle sits at -1 at rest, +1 at full — remap to [0, 1]
                    val = (val + 1.0) / 2.0
                else:
                    # Stick/button/pot mapped to a trigger: clamp to [0, 1] as-is
                    val = max(0.0, min(1.0, val))
            state.set(slot, val)
    return state

# ═══════════════════════════════════════════════════════════════════
#  Main Application
# ═══════════════════════════════════════════════════════════════════

class App(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("RC Controller Mapper")
        self.configure(bg=BG)
        self.minsize(980, 660)
        _style()

        self._devices:  list[DeviceInfo]       = []
        self._device:   Optional[DeviceInfo]   = None
        self._channels: list[ChannelConfig]    = []
        self._mapping:  dict[str, dict]        = {}

        # Controller layout (xbox or ps5)
        self._layout_key = "xbox"
        self._layout     = XBOX_LAYOUT

        self._reader:   Optional[BoxerReader]  = None
        self._emitter                          = None
        self._running   = False

        # Dedicated output thread state
        self._out_thread: Optional[threading.Thread] = None
        self._out_state:  ControllerState = ControllerState(XBOX_LAYOUT)
        self._out_lock    = threading.Lock()
        self._latency     = LatencyMonitor(window=500)

        # Wiggle-to-bind
        self._wiggle:   Optional[WiggleDetector] = None
        self._pending_xbox_slot: Optional[str]   = None

        self._build_ui()
        self._scan()
        # Auto-load last profile if it exists
        last = _load_last_profile_path()
        if last:
            try:
                self._load_profile_from_path(last, silent=True)
            except Exception:
                pass
        self._schedule_refresh()

    def _build_ui(self):
        hdr = tk.Frame(self, bg=BG2, pady=10)
        hdr.pack(fill="x")
        tk.Label(hdr, text="🎮  RC Controller Mapper", font=FNH, fg=ACC, bg=BG2).pack(side="left", padx=16)
        self._status_var = tk.StringVar(value="No device")
        tk.Label(hdr, textvariable=self._status_var, fg=DIM, bg=BG2, font=FNS).pack(side="left", padx=8)

        hr = tk.Frame(hdr, bg=BG2)
        hr.pack(side="right", padx=12)
        mkbtn(hr, "📂 Load", self._load_profile).pack(side="left", padx=3)
        mkbtn(hr, "💾 Save", self._save_profile).pack(side="left", padx=3)
        self._hdr_start_btn = mkbtn(hr, "▶  Start", self._toggle, bg=GREEN, fg="#fff", font=FNB)
        self._hdr_start_btn.pack(side="left", padx=(10, 3))

        # Layout toggle row
        layout_row = tk.Frame(self, bg=BG3, pady=6)
        layout_row.pack(fill="x")
        tk.Label(layout_row, text="Target controller:", fg=DIM, bg=BG3, font=FNS).pack(side="left", padx=16)
        self._layout_btns: dict[str, tk.Button] = {}
        for key, layout in EMITTER_LAYOUTS.items():
            b = tk.Button(
                layout_row, text=layout.name,
                bg=ACC if key == self._layout_key else BG4,
                fg="#fff" if key == self._layout_key else DIM,
                font=FNB if key == self._layout_key else FNS,
                relief="flat", cursor="hand2", padx=14, pady=4,
                activebackground=ACC2, activeforeground="#fff",
                command=lambda k=key: self._set_layout(k),
            )
            b.pack(side="left", padx=4)
            self._layout_btns[key] = b

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        self._nb = ttk.Notebook(self)
        self._nb.pack(fill="both", expand=True)
        self._pg_setup = tk.Frame(self._nb, bg=BG)
        self._pg_map   = tk.Frame(self._nb, bg=BG)
        self._pg_run   = tk.Frame(self._nb, bg=BG)
        self._nb.add(self._pg_setup, text="  1 · Setup  ")
        self._nb.add(self._pg_map,   text="  2 · Map  ")
        self._nb.add(self._pg_run,   text="  3 · Run  ")
        self._build_setup_page()
        self._build_map_page()
        self._build_run_page()

        bot = tk.Frame(self, bg=BG2, pady=3)
        bot.pack(fill="x", side="bottom")
        self._bot_var = tk.StringVar(value="Ready")
        tk.Label(bot, textvariable=self._bot_var, fg=DIM, bg=BG2, font=FNS).pack(side="left", padx=12)

    def _set_layout(self, key: str) -> None:
        """Switch between Xbox and PS5 layouts — clears mapping (slots are different)."""
        if key == self._layout_key:
            return
        if self._mapping:
            if not messagebox.askyesno(
                "Switch layout",
                f"Switching to {EMITTER_LAYOUTS[key].name} will clear your current mappings.\nContinue?",
                parent=self,
            ):
                return
        self._layout_key = key
        self._layout     = get_layout(key)
        self._mapping    = {}
        self._out_state  = ControllerState(self._layout)
        # Update toggle button styles
        for k, b in self._layout_btns.items():
            active = (k == key)
            b.config(
                bg=ACC if active else BG4,
                fg="#fff" if active else DIM,
                font=FNB if active else FNS,
            )
        # Only rebuild the pages that depend on layout — do NOT rescan or touch joystick
        self._build_map_page()
        self._build_run_page()
        self._bot_var.set(f"Switched to {self._layout.name} — remap your channels.")

    # ── Setup page ────────────────────────────────────────────────

    def _build_setup_page(self):
        for w in self._pg_setup.winfo_children():
            w.destroy()
        pg = self._pg_setup
        dev_row = tk.Frame(pg, bg=BG, pady=10)
        dev_row.pack(fill="x", padx=16)
        tk.Label(dev_row, text="Controller:", fg=DIM, bg=BG, font=FN).pack(side="left")
        self._dev_var = tk.StringVar()
        self._dev_cb = ttk.Combobox(dev_row, textvariable=self._dev_var,
                                     state="readonly", width=46, font=FNS)
        self._dev_cb.pack(side="left", padx=8)
        self._dev_cb.bind("<<ComboboxSelected>>", self._on_device_selected)
        mkbtn(dev_row, "↺ Scan", self._scan, bg=BG3).pack(side="left")
        mkbtn(dev_row, "Import names…", self._import_names, bg=BG3).pack(side="left", padx=(16, 0))
        tk.Frame(pg, bg=BORDER, height=1).pack(fill="x", padx=16)
        if not self._channels:
            tk.Label(pg, text="Scan for a controller to begin.",
                     fg=DIM, bg=BG, font=FN).pack(pady=40)
            return

        # Device profile banner
        banner_bg = BG3 if (self._device and self._device.is_known) else BG2
        banner = tk.Frame(pg, bg=banner_bg, pady=6)
        banner.pack(fill="x", padx=16, pady=(6, 2))
        if self._device and self._device.is_known:
            tk.Label(banner, text=f"✓  Recognised: {self._device.display_name}",
                     fg=GREEN, bg=banner_bg, font=FNB).pack(side="left", padx=12)
            tk.Label(banner, text="Channel names and types pre-filled from built-in profile.",
                     fg=DIM, bg=banner_bg, font=FNS).pack(side="left", padx=8)
        else:
            tk.Label(banner, text="⚠  Unknown controller — all channels set to Unset.",
                     fg=AMBER, bg=banner_bg, font=FNB).pack(side="left", padx=12)
            tk.Label(banner,
                     text="Move each control and click Identify, or set types manually.",
                     fg=DIM, bg=banner_bg, font=FNS).pack(side="left", padx=8)

        hdr = tk.Frame(pg, bg=BG3)
        hdr.pack(fill="x", padx=16, pady=(4, 1))
        for text, w in [("Source",10),("Name",14),("Type",16),("Deadzone",11),("Inv",5),("Live",20),("",9)]:
            tk.Label(hdr, text=text, fg=DIM, bg=BG3, font=FNB,
                     width=w, anchor="w").pack(side="left", padx=6, pady=4)
        wrap = tk.Frame(pg, bg=BG)
        wrap.pack(fill="both", expand=True, padx=16)
        cv = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        self._setup_inner = tk.Frame(cv, bg=BG)
        self._setup_inner.bind("<Configure>",
            lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=self._setup_inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        def _sc(e): cv.yview_scroll(int(-1*(e.delta/120)), "units")
        cv.bind("<MouseWheel>", _sc)
        self._setup_inner.bind("<MouseWheel>", _sc)
        self._setup_rows = []
        for i, ch in enumerate(self._channels):
            rb = BG if i % 2 == 0 else BG2
            row = tk.Frame(self._setup_inner, bg=rb)
            row.pack(fill="x", pady=1)
            src = f"{'ax' if ch.source_type=='axis' else 'btn'}[{ch.source_index}]"
            tk.Label(row, text=src, fg=DIM, bg=rb, font=FNM,
                     width=10, anchor="w").pack(side="left", padx=6, pady=5)
            nv = tk.StringVar(value=ch.name)
            def _nc(_, c=ch, v=nv): c.name = v.get(); self._refresh_map_names()
            e = tk.Entry(row, textvariable=nv, bg=BG3, fg=TEXT, font=FNS,
                         relief="flat", width=14, insertbackground=TEXT)
            e.pack(side="left", padx=6)
            e.bind("<FocusOut>", _nc); e.bind("<Return>", _nc)
            tv = tk.StringVar(value=ch.channel_type)
            def _tc(_, c=ch, v=tv):
                c.channel_type = v.get()
                dz = {"Stick Axis":0.05,"Throttle":0.02,"2-Pos Switch":0.35,
                      "3-Pos Switch":0.25,"Pot / Dial":0.02,"Button":0.5,"Aux":0.05}
                if v.get() in dz: c.deadzone = dz[v.get()]
                self._refresh_map_names()
            tcb = ttk.Combobox(row, textvariable=tv, values=CHANNEL_TYPES,
                               state="readonly", width=16, font=FNS)
            tcb.pack(side="left", padx=6)
            tcb.bind("<<ComboboxSelected>>", _tc)
            dv = tk.DoubleVar(value=ch.deadzone)
            dlv = tk.StringVar(value=f"{int(ch.deadzone*100)}%")
            def _dc(_, c=ch, v=dv, lv=dlv):
                c.deadzone = round(v.get(), 3); lv.set(f"{int(c.deadzone*100)}%")
            df = tk.Frame(row, bg=rb); df.pack(side="left", padx=4)
            ttk.Scale(df, from_=0.0, to=0.45, variable=dv, orient="horizontal",
                      length=80, command=_dc).pack(side="left")
            tk.Label(df, textvariable=dlv, fg=DIM, bg=rb, font=FNS, width=4).pack(side="left")
            iv = tk.BooleanVar(value=ch.invert)
            def _ic(c=ch, v=iv): c.invert = v.get()
            inf = tk.Frame(row, bg=rb); inf.pack(side="left", padx=4)
            tk.Label(inf, text="Inv", fg=DIM, bg=rb, font=FNS).pack(side="left")
            tk.Checkbutton(inf, variable=iv, bg=rb, activebackground=rb,
                           selectcolor=BG3, bd=0, command=_ic).pack(side="left")
            bcv = tk.Canvas(row, bg=BG3, height=12, width=160, bd=0, highlightthickness=0)
            bcv.pack(side="left", padx=8)
            bcv.create_line(80, 0, 80, 12, fill="#444", width=1)
            bid = bcv.create_rectangle(80, 1, 80, 11,
                fill=CHANNEL_TYPE_COLOURS.get(ch.channel_type, ACC), outline="")
            numv = tk.StringVar(value="0.000")
            tk.Label(row, textvariable=numv, fg=DIM, bg=rb, font=FNM, width=7).pack(side="left")

            # Warning: pot role on a button source can only give 0/1
            if ch.source_type == "button" and ch.channel_type == "Pot / Dial":
                warn = tk.Label(row, text="⚠ digital only", fg=AMBER, bg=rb, font=FNS)
                warn.pack(side="left", padx=4)
                Tooltip(warn,
                        "This channel is reported by the controller as a digital button\n"
                        "(0 or 1 only) — smooth pot values are not available.\n\n"
                        "On the Radiomaster Boxer, S1/S2 pots can be made analogue by\n"
                        "going to Model Setup → USB Joystick in EdgeTX and assigning\n"
                        "the pot to an extra axis output instead of a button.\n"
                        "It will then appear as a new axis (e.g. Axis 8) after rescanning.")

            # Identify button — only for axis channels on unknown controllers
            if ch.source_type == "axis":
                id_btn = mkbtn(row, "Identify", lambda c=ch, tv=tv, dv=dv, dlv=dlv:
                               self._identify_axis(c, tv, dv, dlv),
                               bg=BG4, font=FNS)
                id_btn.pack(side="left", padx=4)
                Tooltip(id_btn,
                        "Move this control for ~1.5s then release.\n"
                        "The app will guess its type (stick, switch, pot, throttle)\n"
                        "and set it automatically.")

            self._setup_rows.append({"ch":ch,"bcv":bcv,"bid":bid,"numv":numv})

    def _update_setup_bars(self, frame: Frame):
        for row in self._setup_rows:
            ch = row["ch"]
            if ch.source_type == "axis" and ch.source_index < len(frame.axes):
                raw = frame.axes[ch.source_index]
            elif ch.source_type == "button" and ch.source_index < len(frame.buttons):
                raw = 1.0 if frame.buttons[ch.source_index] else 0.0
            else:
                continue
            v = max(-1., min(1., raw))
            w = int(abs(v) * 78); cx = 80
            x1, x2 = (cx, cx+w) if v >= 0 else (cx-w, cx)
            cv = row["bcv"]; bid = row["bid"]
            cv.coords(bid, x1, 1, x2, 11)
            cv.itemconfig(bid, fill=CHANNEL_TYPE_COLOURS.get(ch.channel_type, ACC)
                          if abs(v) > ch.deadzone else "#444")
            row["numv"].set(f"{v:+.3f}")

    def _identify_axis(self, ch: ChannelConfig, type_var: tk.StringVar,
                       dz_var: tk.DoubleVar, dz_lbl: tk.StringVar) -> None:
        """
        Run AxisBehaviourSampler on one axis for 1.5s, then apply the guess
        to that channel's type dropdown and deadzone slider.
        Shows a small modal countdown so the user knows to move the control.
        """
        if not self._reader:
            messagebox.showinfo("Not ready", "Scan for a controller first.", parent=self)
            return

        # Small countdown dialog
        dlg = tk.Toplevel(self)
        dlg.title("Identifying…")
        dlg.configure(bg=BG2)
        dlg.resizable(False, False)
        dlg.grab_set()

        tk.Label(dlg, text=f"Move  '{ch.name}'  now",
                 fg=ACC, bg=BG2, font=FNB, pady=8, padx=24).pack()
        tk.Label(dlg, text="Hold it at its extreme position for 1.5 seconds",
                 fg=DIM, bg=BG2, font=FNS, pady=2, padx=24).pack()

        bar_cv = tk.Canvas(dlg, bg=BG3, height=8, width=260, bd=0,
                           highlightthickness=0)
        bar_cv.pack(padx=24, pady=8)
        bar_id = bar_cv.create_rectangle(0, 0, 0, 8, fill=ACC, outline="")

        result_lbl = tk.Label(dlg, text="", fg=GREEN, bg=BG2, font=FNB, pady=6)
        result_lbl.pack()

        sampler = AxisBehaviourSampler(self._reader.frame, ch.source_index, duration=1.5)
        duration = 1.5
        t_start  = time.perf_counter()

        def _tick():
            elapsed  = time.perf_counter() - t_start
            progress = min(elapsed / duration, 1.0)
            bar_cv.coords(bar_id, 0, 0, int(260 * progress), 8)
            if progress < 1.0:
                dlg.after(33, _tick)

        def _on_result(guess: str):
            # Called from sampler thread — use after() to touch UI
            def _apply():
                result_lbl.config(text=f"Detected: {guess}")
                # Apply type
                ch.channel_type = guess
                type_var.set(guess)
                # Apply deadzone
                dz = TYPE_DEADZONE.get(guess, 0.05)
                ch.deadzone = dz
                dz_var.set(dz)
                dz_lbl.set(f"{int(dz*100)}%")
                # Close dialog after a brief pause so user can read result
                dlg.after(800, dlg.destroy)
            self.after(0, _apply)

        sampler.start(_on_result)
        _tick()
        self.wait_window(dlg)

    # ── Map page ──────────────────────────────────────────────────

    def _build_map_page(self):
        for w in self._pg_map.winfo_children():
            w.destroy()
        pg = self._pg_map
        info = tk.Frame(pg, bg=BG3, pady=7)
        info.pack(fill="x")
        tk.Label(info, text="Click a diagram part to select it, then click Assign.  "
                            "Or just wiggle the physical control — it auto-detects!",
                 fg=DIM, bg=BG3, font=FNS).pack(side="left", padx=16)

        # Wiggle status bar
        self._wiggle_frame = tk.Frame(pg, bg=BG, pady=4)
        self._wiggle_frame.pack(fill="x", padx=16)
        self._wiggle_lbl = tk.Label(self._wiggle_frame, text="", fg=AMBER, bg=BG, font=FNB)
        self._wiggle_lbl.pack(side="left")
        self._wiggle_bar_cv = tk.Canvas(self._wiggle_frame, bg=BG3, height=8, width=200,
                                         bd=0, highlightthickness=0)
        self._wiggle_bar_cv.pack(side="left", padx=8)
        self._wiggle_bar_id = self._wiggle_bar_cv.create_rectangle(0, 0, 0, 8,
                                                                     fill=AMBER, outline="")
        self._wiggle_best = tk.Label(self._wiggle_frame, text="", fg=ACC, bg=BG, font=FNS)
        self._wiggle_best.pack(side="left", padx=8)

        diag_row = tk.Frame(pg, bg=BG, pady=6)
        diag_row.pack(fill="x")
        DiagramClass = PS5Diagram if self._layout_key == "ps5" else XboxDiagram
        self._diagram = DiagramClass(diag_row)
        self._diagram.pack(anchor="center")
        self._diagram.on_slot_click(self._on_diagram_click)

        self._pending_var = tk.StringVar(value="")
        tk.Label(pg, textvariable=self._pending_var, fg=AMBER, bg=BG, font=FNB).pack(pady=2)
        tk.Frame(pg, bg=BORDER, height=1).pack(fill="x", padx=16)

        hdr = tk.Frame(pg, bg=BG3)
        hdr.pack(fill="x", padx=16, pady=(6, 1))
        for text, w in [("Src",5),("Channel",20),("Type",16),("→ Xbox slot",24),("",10)]:
            tk.Label(hdr, text=text, fg=DIM, bg=BG3, font=FNB,
                     width=w, anchor="w").pack(side="left", padx=6, pady=3)

        wrap = tk.Frame(pg, bg=BG)
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        cv = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        self._assign_inner = tk.Frame(cv, bg=BG)
        self._assign_inner.bind("<Configure>",
            lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.create_window((0, 0), window=self._assign_inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        def _sc(e): cv.yview_scroll(int(-1*(e.delta/120)), "units")
        cv.bind("<MouseWheel>", _sc)
        self._assign_inner.bind("<MouseWheel>", _sc)
        self._build_channel_panel()

    def _build_channel_panel(self):
        if not hasattr(self, "_assign_inner"):
            return
        for w in self._assign_inner.winfo_children():
            w.destroy()
        if not self._channels:
            tk.Label(self._assign_inner, text="No channels — complete Setup first.",
                     fg=DIM, bg=BG, font=FNS).pack(padx=12, pady=20)
            return
        assigned: dict[str, list[str]] = {}
        for slot, entry in self._mapping.items():
            cn = entry.get("channel_name", "")
            pos = entry.get("switch_pos", "")
            lbl = slot + (f" [{pos}]" if pos else "")
            assigned.setdefault(cn, []).append(lbl)
        for i, ch in enumerate(self._channels):
            rb = BG if i % 2 == 0 else BG2
            row = tk.Frame(self._assign_inner, bg=rb)
            row.pack(fill="x", pady=1)
            col = CHANNEL_TYPE_COLOURS.get(ch.channel_type, BORDER)
            tk.Frame(row, bg=col, width=4).pack(side="left", fill="y")
            src = f"ax{ch.source_index}" if ch.source_type == "axis" else f"b{ch.source_index}"
            tk.Label(row, text=src, fg=DIM, bg=rb, font=FNM,
                     width=5, anchor="w").pack(side="left", padx=(4,2), pady=4)
            tk.Label(row, text=ch.name, fg=TEXT, bg=rb, font=FNS,
                     width=18, anchor="w").pack(side="left", padx=4)
            tk.Label(row, text=ch.channel_type, fg=DIM, bg=rb, font=FNS,
                     width=15, anchor="w").pack(side="left", padx=4)
            slots_text = ",  ".join(assigned.get(ch.name, [])) or "—"
            tk.Label(row, text=slots_text,
                     fg=ACC if ch.name in assigned else DIM,
                     bg=rb, font=FNS, width=22, anchor="w").pack(side="left", padx=4)
            def _assign(c=ch): self._on_channel_click(c)
            mkbtn(row, "Assign", _assign, bg=BG4, font=FNS).pack(side="left", padx=4)
            if ch.name in assigned:
                def _rm(name=ch.name):
                    to_del = [s for s, e in self._mapping.items()
                              if e.get("channel_name") == name]
                    for s in to_del: del self._mapping[s]
                    if hasattr(self, "_diagram"): self._diagram.clear_highlight()
                    self._pending_xbox_slot = None; self._pending_var.set("")
                    self._build_channel_panel()
                mkbtn(row, "✕", _rm, bg=BG, fg=RED, font=FNS).pack(side="left")

    def _on_diagram_click(self, slot: str) -> None:
        self._pending_xbox_slot = slot
        self._diagram.highlight_slot(slot)
        assigned = self._mapping.get(slot)
        if assigned:
            self._pending_var.set(f"Selected: {slot}  (currently: {assigned.get('channel_name','?')}) — Assign to replace")
        else:
            self._pending_var.set(f"Selected: {slot}  — wiggle a control or click Assign below")
        self._start_wiggle(slot)

    def _on_channel_click(self, ch: ChannelConfig) -> None:
        if not self._pending_xbox_slot:
            self._bot_var.set("Click a controller part on the diagram first.")
            return
        self._cancel_wiggle()
        slot = self._pending_xbox_slot
        if ch.channel_type in SWITCH_POSITIONS:
            pos = self._ask_switch_position(ch)
            if pos is None: return
            self._mapping[slot] = {"channel_name": ch.name, "switch_pos": pos, "value": 1.0}
        else:
            self._mapping[slot] = {"channel_name": ch.name}
        self._diagram.clear_highlight()
        self._pending_xbox_slot = None
        self._pending_var.set(f"✓  {ch.name}  →  {slot}")
        self._build_channel_panel()
        self._bot_var.set(f"Assigned {ch.name} → {slot}")

    def _ask_switch_position(self, ch: ChannelConfig) -> Optional[str]:
        positions = SWITCH_POSITIONS.get(ch.channel_type, ["Up", "Down"])
        dlg = tk.Toplevel(self); dlg.title("Switch position")
        dlg.configure(bg=BG2); dlg.resizable(False, False); dlg.grab_set()
        tk.Label(dlg, text=f"Which position of '{ch.name}' fires this?",
                 fg=TEXT, bg=BG2, font=FN, pady=12, padx=16).pack()
        result = [None]
        def _pick(p): result[0] = p; dlg.destroy()
        row = tk.Frame(dlg, bg=BG2, pady=8); row.pack()
        for pos in positions:
            mkbtn(row, pos, lambda p=pos: _pick(p), bg=BG3).pack(side="left", padx=6)
        mkbtn(row, "Cancel", dlg.destroy, bg=RED).pack(side="left", padx=6)
        self.wait_window(dlg)
        return result[0]

    # ── Wiggle-to-bind ────────────────────────────────────────────

    def _start_wiggle(self, slot: str) -> None:
        if not self._reader or not self._channels: return
        self._cancel_wiggle()
        self._wiggle = WiggleDetector(self._reader.frame, self._channels,
                                       threshold=0.25, duration=3.0)
        self._wiggle.start(on_result=lambda ch: self.after(0, lambda: self._wiggle_result(ch, slot)))

    def _cancel_wiggle(self) -> None:
        if self._wiggle: self._wiggle.cancel(); self._wiggle = None
        if hasattr(self, "_wiggle_lbl"): self._wiggle_lbl.config(text="")
        if hasattr(self, "_wiggle_bar_cv"): self._wiggle_bar_cv.coords(self._wiggle_bar_id, 0, 0, 0, 8)
        if hasattr(self, "_wiggle_best"): self._wiggle_best.config(text="")

    def _wiggle_result(self, ch: Optional[ChannelConfig], slot: str) -> None:
        self._cancel_wiggle()
        if ch is None or self._pending_xbox_slot != slot: return
        if ch.channel_type in SWITCH_POSITIONS:
            pos = self._ask_switch_position(ch)
            if pos is None: return
            self._mapping[slot] = {"channel_name": ch.name, "switch_pos": pos, "value": 1.0}
        else:
            self._mapping[slot] = {"channel_name": ch.name}
        self._diagram.clear_highlight()
        self._pending_xbox_slot = None
        self._pending_var.set(f"✓  Wiggle detected: {ch.name}  →  {slot}")
        self._build_channel_panel()
        self._bot_var.set(f"Auto-assigned {ch.name} → {slot}")

    def _update_wiggle_ui(self) -> None:
        if not self._wiggle or not self._wiggle._running: return
        prog = self._wiggle.progress
        self._wiggle_bar_cv.coords(self._wiggle_bar_id, 0, 0, int(200*prog), 8)
        remaining = max(1, int((1.0 - prog) * 3.0) + 1)
        best = self._wiggle.best_ch
        if best:
            self._wiggle_lbl.config(text=f"Wiggling… {remaining}s")
            self._wiggle_best.config(text=f"Best: {best.name} ({self._wiggle.best_delta:.2f})")
        else:
            self._wiggle_lbl.config(text=f"Wiggle a control… {remaining}s")
            self._wiggle_best.config(text="")

    def _refresh_map_names(self) -> None:
        self._build_channel_panel()

    # ── Run page ──────────────────────────────────────────────────

    def _build_run_page(self):
        for w in self._pg_run.winfo_children(): w.destroy()
        pg = self._pg_run
        ctrl = tk.Frame(pg, bg=BG2, pady=14); ctrl.pack(fill="x")
        self._run_status = tk.StringVar(value="Stopped")
        tk.Label(ctrl, textvariable=self._run_status, fg=DIM, bg=BG2, font=FNS).pack(side="left", padx=16)
        self._null_var = tk.BooleanVar(value=False)
        tk.Checkbutton(ctrl, text="Test mode (no ViGEm)", variable=self._null_var,
                       bg=BG2, fg=DIM, selectcolor=BG3, activebackground=BG2, font=FNS).pack(side="left", padx=16)
        run_btn_text = "■  Stop" if self._running else "▶  Start"
        run_btn_bg   = RED      if self._running else GREEN
        self._start_btn = mkbtn(ctrl, run_btn_text, self._toggle, bg=run_btn_bg, fg="#fff", font=FNB)
        self._start_btn.pack(side="right", padx=16)
        tk.Frame(pg, bg=BORDER, height=1).pack(fill="x")

        lat = tk.Frame(pg, bg=BG3, pady=6); lat.pack(fill="x", padx=16, pady=(8, 4))
        tk.Label(lat, text="Input → Output latency:", fg=DIM, bg=BG3, font=FNB).pack(side="left", padx=12)
        self._lat_var = tk.StringVar(value="—")
        tk.Label(lat, textvariable=self._lat_var, fg=ACC, bg=BG3, font=FNM, width=42, anchor="w").pack(side="left", padx=8)
        Tooltip(lat, "Measures time from SDL2 frame capture to ViGEm write.\n"
                     "~4ms typical at 250Hz with Windows high-res timer enabled.")

        df = tk.Frame(pg, bg=BG, pady=12); df.pack()
        tk.Label(df, text="Live output", fg=DIM, bg=BG, font=FNB).pack(pady=(0, 6))
        DiagramClass = PS5Diagram if self._layout_key == "ps5" else XboxDiagram
        self._run_diagram = DiagramClass(df)
        self._run_diagram.pack()

        vf = tk.Frame(pg, bg=BG2); vf.pack(fill="x", padx=40, pady=8)
        self._val_vars: dict[str, tk.StringVar] = {}
        all_slots = self._layout.axes + self._layout.triggers + self._layout.buttons
        for i, slot in enumerate(all_slots):
            r, c = divmod(i, 3)
            f = tk.Frame(vf, bg=BG2); f.grid(row=r, column=c, padx=8, pady=2, sticky="w")
            tk.Label(f, text=f"{slot}:", fg=DIM, bg=BG2, font=FNS, width=18, anchor="w").pack(side="left")
            var = tk.StringVar(value="0.000"); self._val_vars[slot] = var
            tk.Label(f, textvariable=var, fg=TEXT, bg=BG2, font=FNM, width=7).pack(side="left")

    # ── Device handling ───────────────────────────────────────────

    def _scan(self):
        self._devices = scan_devices()
        if not self._devices:
            self._dev_cb["values"] = ["No controllers found"]
            self._dev_var.set("No controllers found")
            self._status_var.set("No controllers found"); return
        labels = []
        for d in self._devices:
            tag = f" [{d.display_name}]" if d.is_known else " [Unknown]"
            labels.append(f"[{d.index}] {d.name}{tag}  ({d.num_axes} axes, {d.num_buttons} btns)")
        self._dev_cb["values"] = labels
        # Auto-select first known RC controller, else device 0
        sel = next((i for i, d in enumerate(self._devices) if d.is_known), 0)
        self._dev_cb.current(sel)
        self._load_device(self._devices[sel])

    def _on_device_selected(self, _=None):
        idx = self._dev_cb.current()
        if 0 <= idx < len(self._devices): self._load_device(self._devices[idx])

    def _load_device(self, d: DeviceInfo):
        self._device   = d
        self._channels = make_default_channels(d)
        self._mapping  = {}
        profile_note = f"  —  {d.display_name}" if d.is_known else "  —  unknown controller"
        self._status_var.set(f"{d.name}{profile_note}  ({d.num_axes} axes, {d.num_buttons} buttons)")
        self._rebuild_all()
        if self._reader: self._reader.stop()
        self._reader = BoxerReader(device_index=d.index, poll_hz=250)
        self._reader.start()

    def _import_names(self):
        path = filedialog.askopenfilename(title="Import channel names",
            filetypes=[("YAML","*.yml *.yaml"),("JSON","*.json"),("All","*.*")])
        if not path or not self._channels: return
        n = import_channel_names_from_file(path, self._channels)
        if n:
            messagebox.showinfo("Imported", f"Imported {n} name(s).", parent=self)
            self._rebuild_all()
        else:
            messagebox.showwarning("No names found", "Couldn't find channel names in that file.", parent=self)

    # ── Profile I/O ───────────────────────────────────────────────

    def _save_profile(self):
        if not self._channels:
            messagebox.showinfo("Nothing to save", "Set up a device first.", parent=self); return
        path = filedialog.asksaveasfilename(title="Save profile", defaultextension=".json",
            filetypes=[("Profile JSON","*.json")], initialfile="rc_profile.json")
        if not path: return
        try:
            Profile(
                device_name = self._device.name if self._device else "",
                channels    = self._channels,
                mapping     = self._mapping,
                layout_key  = self._layout_key,
            ).save(path)
            _save_last_profile_path(path)
            self._bot_var.set(f"Saved: {Path(path).name}")
        except Exception as e:
            messagebox.showerror("Save error", str(e), parent=self)

    def _load_profile(self):
        path = filedialog.askopenfilename(title="Load profile",
            filetypes=[("Profile JSON","*.json"),("All","*.*")])
        if not path: return
        self._load_profile_from_path(path)

    def _load_profile_from_path(self, path: str, silent: bool = False):
        try:
            p = Profile.load(path)
            self._channels   = p.channels
            self._mapping    = p.mapping
            # Restore layout — switch silently (no confirmation needed on load)
            if p.layout_key != self._layout_key:
                self._layout_key = p.layout_key
                self._layout     = get_layout(p.layout_key)
                self._out_state  = ControllerState(self._layout)
                for k, b in self._layout_btns.items():
                    active = (k == self._layout_key)
                    b.config(bg=ACC if active else BG4,
                             fg="#fff" if active else DIM,
                             font=FNB if active else FNS)
            _save_last_profile_path(path)
            if not silent:
                self._bot_var.set(
                    f"Loaded: {Path(path).name}  [{self._layout.name}]"
                )
            else:
                self._bot_var.set(
                    f"Auto-loaded: {Path(path).name}  [{self._layout.name}]"
                )
            self._rebuild_all()
        except Exception as e:
            if not silent:
                messagebox.showerror("Load error", str(e), parent=self)

    # ── Pipeline ──────────────────────────────────────────────────

    def _toggle(self):
        if self._running: self._stop()
        else: self._start()

    def _start(self):
        if not self._channels:
            messagebox.showwarning("Not ready", "Complete Setup first.", parent=self); return
        if not self._mapping:
            messagebox.showwarning("Not ready", "Map some channels first.", parent=self); return
        try:
            self._emitter = build_emitter(self._layout_key, test_mode=self._null_var.get())
            self._emitter.open()
        except RuntimeError as e:
            msg = str(e)
            # Detect the common "dynlib/dll not found" ViGEm driver error and give
            # a clean, actionable message instead of the raw exception dump.
            if "dynlib" in msg or "dll" in msg.lower() or "ViGEm" in msg:
                messagebox.showerror(
                    "ViGEm Bus driver not installed",
                    "The ViGEm Bus driver is required but not installed on this PC.\n\n"
                    "To fix this:\n"
                    "  1. Go to:  https://github.com/nefarius/ViGEmBus/releases/latest\n"
                    "  2. Download:  ViGEmBus_Setup_x64.exe\n"
                    "  3. Run it and click Install\n"
                    "  4. No reboot needed — press Start again\n\n"
                    "Alternatively, tick 'Test mode' to use the app without the driver.",
                    parent=self,
                )
            else:
                messagebox.showerror("Backend error", msg, parent=self)
            return
        self._running    = True
        self._out_state  = ControllerState(self._layout)
        self._out_thread = threading.Thread(target=self._output_loop, daemon=True, name="OutputThread")
        self._out_thread.start()
        mode = "Test (Null)" if self._null_var.get() else self._layout.name
        self._start_btn.config(text="■  Stop", bg=RED)
        self._hdr_start_btn.config(text="■  Stop", bg=RED)
        self._run_status.set(f"Running — {mode}")
        self._nb.select(2)

    def _stop(self):
        self._running = False
        if self._out_thread: self._out_thread.join(timeout=1.0)
        if self._emitter: self._emitter.close(); self._emitter = None
        self._start_btn.config(text="▶  Start", bg=GREEN)
        self._hdr_start_btn.config(text="▶  Start", bg=GREEN)
        self._run_status.set("Stopped")

    def _output_loop(self) -> None:
        """250Hz output thread — completely independent of 30fps UI refresh."""
        interval = 1.0 / 250
        layout   = self._layout
        while self._running:
            t0 = time.perf_counter()
            if self._reader and self._channels:
                frame  = self._reader.frame
                sw_inv = self._device.switches_inverted if self._device else True
                self._latency.mark_input()
                state  = build_controller_state(frame, self._channels,
                                                self._mapping, layout, sw_inv)
                try:
                    self._emitter.write(state)
                    self._latency.mark_output()
                except Exception as e:
                    self.after(0, lambda msg=str(e): self._handle_emitter_error(msg))
                    break
                with self._out_lock:
                    self._out_state = state
            elapsed = time.perf_counter() - t0
            rem = interval - elapsed
            if rem > 0.0005: time.sleep(rem)

    def _handle_emitter_error(self, msg: str) -> None:
        self._stop(); messagebox.showerror("Emitter error", msg, parent=self)

    # ── Refresh loop (UI, 30fps) ──────────────────────────────────

    def _schedule_refresh(self):
        self._refresh(); self.after(33, self._schedule_refresh)

    def _refresh(self):
        if not self._reader: return
        frame  = self._reader.frame
        layout = self._layout
        if self._nb.index(self._nb.select()) == 0:
            self._update_setup_bars(frame)
        self._update_wiggle_ui()
        if self._running:
            with self._out_lock: state = self._out_state
        else:
            sw_inv = self._device.switches_inverted if self._device else True
            state  = build_controller_state(frame, self._channels,
                                            self._mapping, layout, sw_inv)
        if hasattr(self, "_diagram"):     self._diagram.set_state(state)
        if hasattr(self, "_run_diagram"): self._run_diagram.set_state(state)
        if hasattr(self, "_val_vars"):
            for slot, var in self._val_vars.items():
                if slot in state.axes:
                    var.set(f"{state.axes.get(slot, 0):+.3f}")
                else:
                    var.set("ON" if state.buttons.get(slot) else "---")
        if self._running and hasattr(self, "_lat_var"):
            self._lat_var.set(self._latency.summary)

    def _rebuild_all(self):
        self._build_setup_page(); self._build_map_page(); self._build_run_page()

    def on_close(self):
        self._cancel_wiggle(); self._stop()
        if self._reader: self._reader.stop()
        self.destroy()


if __name__ == "__main__":
    app = App()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    app.mainloop()
