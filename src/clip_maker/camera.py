"""Fluid FFmpeg camera pan/zoom keyframe expressions and impact FX filters."""

from __future__ import annotations

from dataclasses import dataclass

ANCHOR_X_MAP: dict[str, float] = {
    "left": 0.22,
    "center": 0.50,
    "right": 0.80,
}


@dataclass(frozen=True)
class CameraKeyframe:
    """Normalized camera target at relative timestamp t (x, y in [0.0, 1.0], zoom >= 1.0)."""

    t: float
    x: float = 0.5
    y: float = 0.5
    zoom: float = 1.0


@dataclass(frozen=True)
class FxCue:
    """Visual FX cue applied cleanly inside the FFmpeg video filter graph."""

    type: str  # "screen_shake" | "bw_flash" | "zoom_punch"
    at_sec: float
    duration_sec: float = 0.35
    strength: float = 1.15


def _build_piecewise_expr(points: list[tuple[float, float]], time_var: str = "t") -> str:
    """Build a continuous piecewise-linear FFmpeg expression over time_var (`t` or `in_time`)."""
    if not points:
        return "0.5"
    sorted_pts = sorted(points, key=lambda p: p[0])
    if len(sorted_pts) == 1:
        return f"{sorted_pts[0][1]:.4f}"

    # Start from the last value as fallback, wrap backwards with if(lt(time_var, ...))
    expr = f"{sorted_pts[-1][1]:.4f}"
    for i in range(len(sorted_pts) - 2, -1, -1):
        t0, v0 = sorted_pts[i]
        t1, v1 = sorted_pts[i + 1]
        dt = max(0.001, t1 - t0)
        if abs(v1 - v0) < 1e-5:
            seg = f"{v0:.4f}"
        else:
            dv = v1 - v0
            seg = f"({v0:.4f}+({dv:.4f})*({time_var}-{t0:.3f})/{dt:.3f})"
        expr = f"if(lt({time_var},{t1:.3f}),{seg},{expr})"

    t_first, v_first = sorted_pts[0]
    if t_first > 0.0:
        expr = f"if(lt({time_var},{t_first:.3f}),{v_first:.4f},{expr})"
    return expr


def build_camera_filter_chain(
    target_w: int,
    target_h: int,
    crop_hud_ratio: float = 0.86,
    crop_x_anchor: str | None = None,
    camera_keyframes: list[CameraKeyframe] | None = None,
    fx_cues: list[FxCue] | None = None,
) -> str:
    """Return an FFmpeg video filter chain for smooth 60fps panning, anchoring, shake, and B&W flash.

    Preserves native 60fps by scaling the HUD-free frame to target_h (times max zoom)
    and evaluating dynamic `x`/`y` expressions per frame inside `crop`.
    """
    keyframes = list(camera_keyframes or [])
    fx_list = list(fx_cues or [])

    if not keyframes:
        anchor_x = ANCHOR_X_MAP.get((crop_x_anchor or "center").lower(), 0.50)
        keyframes = [CameraKeyframe(t=0.0, x=anchor_x, y=0.50, zoom=1.0)]

    # Do NOT permanently scale by max_zoom (prevents forced excessive zoom across the whole clip)
    scaled_h = target_h if target_h % 2 == 0 else target_h + 1

    x_norm_expr = _build_piecewise_expr([(kf.t, min(1.0, max(0.0, kf.x))) for kf in keyframes])
    y_norm_expr = _build_piecewise_expr([(kf.t, min(1.0, max(0.0, kf.y))) for kf in keyframes])

    x_expr = f"(iw-ow)*({x_norm_expr})"
    y_expr = f"(ih-oh)*({y_norm_expr})"

    shake_terms_x: list[str] = []
    shake_terms_y: list[str] = []
    post_filters: list[str] = []

    for cue in fx_list:
        t0 = max(0.0, cue.at_sec)
        t1 = t0 + max(0.05, cue.duration_sec)
        if cue.type == "screen_shake":
            amp = max(6.0, min(40.0, (cue.strength - 1.0) * 120.0 if cue.strength > 1.0 else 18.0))
            shake_terms_x.append(
                f"if(between(t,{t0:.3f},{t1:.3f}),{amp:.1f}*sin((t-{t0:.3f})*65)*exp(-(t-{t0:.3f})*6),0)"
            )
            shake_terms_y.append(
                f"if(between(t,{t0:.3f},{t1:.3f}),{amp * 0.6:.1f}*cos((t-{t0:.3f})*55)*exp(-(t-{t0:.3f})*6),0)"
            )
        elif cue.type == "bw_flash":
            post_filters.append(f"hue=s=0:enable='between(t,{t0:.3f},{t1:.3f})'")
        elif cue.type == "zoom_punch":
            # Subtle brightness/contrast pop synchronized with impact SFX
            post_filters.append(
                f"eq=contrast=1.12:brightness=0.04:enable='between(t,{t0:.3f},{t1:.3f})'"
            )

    if shake_terms_x:
        x_expr = f"({x_expr})+{'+'.join(shake_terms_x)}"
    if shake_terms_y:
        y_expr = f"({y_expr})+{'+'.join(shake_terms_y)}"

    clamped_x = f"clip({x_expr},0,iw-ow)"
    clamped_y = f"clip({y_expr},0,ih-oh)"

    filters = [
        f"crop=iw:ih*{crop_hud_ratio:.2f}:0:0",
        f"scale=-2:{scaled_h}:flags=lanczos",
        f"crop=w={target_w}:h={target_h}:x='{clamped_x}':y='{clamped_y}'",
    ]
    filters.extend(post_filters)
    return ",".join(filters)


def build_wide_dynamic_zoom_chain(
    target_w: int = 1080,
    target_h: int = 1080,
    fps: int = 60,
    camera_keyframes: list[CameraKeyframe] | None = None,
    fx_cues: list[FxCue] | None = None,
) -> str:
    """Build a wide-view 60fps zoompan chain with TRUE dynamic zoom only at climax moments.

    Avoids the forced 2.3x vertical zoom on 16:9 MOBAs: shows wide lane context (POV + enemies + skills)
    at zoom=1.0 and smoothly zooms/pans to (x, y, zoom) only during trigger keyframes.
    """
    keyframes = list(camera_keyframes or [CameraKeyframe(t=0.0, x=0.5, y=0.5, zoom=1.0)])
    fx_list = list(fx_cues or [])

    z_expr = _build_piecewise_expr(
        [(kf.t, max(1.0, min(2.5, kf.zoom))) for kf in keyframes], time_var="in_time"
    )
    x_norm = _build_piecewise_expr(
        [(kf.t, min(1.0, max(0.0, kf.x))) for kf in keyframes], time_var="in_time"
    )
    y_norm = _build_piecewise_expr(
        [(kf.t, min(1.0, max(0.0, kf.y))) for kf in keyframes], time_var="in_time"
    )

    # Center the zoomed viewport around normalized (x_norm, y_norm), clamped safely inside [0, iw - iw/zoom]
    x_expr = f"clip(iw*({x_norm})-(iw/zoom)/2,0,iw-iw/zoom)"
    y_expr = f"clip(ih*({y_norm})-(ih/zoom)/2,0,ih-ih/zoom)"

    filters = [
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d=1:s={target_w}x{target_h}:fps={fps}"
    ]

    for cue in fx_list:
        t0 = max(0.0, cue.at_sec)
        t1 = t0 + max(0.05, cue.duration_sec)
        if cue.type == "bw_flash":
            filters.append(f"hue=s=0:enable='between(t,{t0:.3f},{t1:.3f})'")
        elif cue.type == "zoom_punch":
            filters.append(
                f"eq=contrast=1.12:brightness=0.04:enable='between(t,{t0:.3f},{t1:.3f})'"
            )

    return ",".join(filters)
