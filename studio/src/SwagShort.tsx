import React from "react";
import {
  AbsoluteFill,
  Audio,
  CalculateMetadataFunction,
  Composition,
  Easing,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export type CameraKeyframe = {
  t: number;
  x: number; // 0.0 (left) to 1.0 (right)
  y: number; // 0.0 (top) to 1.0 (bottom)
  zoom: number; // 1.0 = normal
};

export type SubtitleEmotion = "Normal" | "ErroSusto" | "Felicidade" | "Tristeza";

export type SubtitleCue = {
  startSec: number;
  endSec: number;
  text: string;
  emotion: SubtitleEmotion;
};

export type SfxCue = {
  src: string; // relative path inside studio/public/
  atSec: number;
  volume?: number; // 0.0 to 1.0
};

export type SwagShortProps = {
  videoSrc: string; // relative path inside studio/public/ (e.g. "media/clip.mp4")
  durationSec: number;
  layoutMode: "blur_wide" | "victor_crop";
  welcomeTitle?: string;
  welcomeDurationSec?: number;
  cameraKeyframes?: CameraKeyframe[];
  subtitleCues?: SubtitleCue[];
  sfxCues?: SfxCue[];
  bwFlash?: { startSec: number; durationSec: number };
};

const EMOTION_STYLES: Record<
  SubtitleEmotion,
  { color: string; fontSize: number; textShadow: string }
> = {
  Normal: {
    color: "#FFFFFF",
    fontSize: 64,
    textShadow: "0 4px 12px rgba(0,0,0,0.95), 0 0 6px #000000",
  },
  ErroSusto: {
    color: "#FF3B3B",
    fontSize: 74,
    textShadow: "0 5px 16px rgba(0,0,0,0.98), 0 0 8px #000000",
  },
  Felicidade: {
    color: "#55FF55",
    fontSize: 68,
    textShadow: "0 4px 14px rgba(0,0,0,0.95), 0 0 6px #000000",
  },
  Tristeza: {
    color: "#7CC4FF",
    fontSize: 64,
    textShadow: "0 4px 14px rgba(0,0,0,0.95), 0 0 6px #000000",
  },
};

function interpolateTrack(
  t: number,
  keyframes: CameraKeyframe[],
  pick: (kf: CameraKeyframe) => number,
  fallback: number,
): number {
  if (!keyframes || keyframes.length === 0) {
    return fallback;
  }
  const sorted = [...keyframes].sort((a, b) => a.t - b.t);
  if (sorted.length === 1) {
    return pick(sorted[0]);
  }
  const inputRange = sorted.map((k) => k.t);
  const outputRange = sorted.map(pick);
  return interpolate(t, inputRange, outputRange, {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.cubic),
  });
}

const calculateMetadata: CalculateMetadataFunction<SwagShortProps> = ({ props }) => {
  const fps = 60;
  const durationSec = Math.max(1, props.durationSec || 10);
  return {
    fps,
    width: 1080,
    height: 1920,
    durationInFrames: Math.round(durationSec * fps),
  };
};

export const SwagShortComponent: React.FC<SwagShortProps> = ({
  videoSrc,
  layoutMode,
  welcomeTitle,
  welcomeDurationSec = 4.0,
  cameraKeyframes = [],
  subtitleCues = [],
  sfxCues = [],
  bwFlash,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  const zoom = interpolateTrack(t, cameraKeyframes, (k) => k.zoom, 1.0);
  const focusX = interpolateTrack(t, cameraKeyframes, (k) => k.x, 0.5);
  const focusY = interpolateTrack(t, cameraKeyframes, (k) => k.y, 0.5);

  const txPercent = (0.5 - focusX) * 100 * (zoom > 1 ? 0.65 : 0);
  const tyPercent = (0.5 - focusY) * 100 * (zoom > 1 ? 0.45 : 0);

  const isBwActive =
    bwFlash !== undefined &&
    t >= bwFlash.startSec &&
    t <= bwFlash.startSec + bwFlash.durationSec;

  const mediaUrl = videoSrc ? staticFile(videoSrc) : "";

  const titleOpacity = welcomeTitle
    ? interpolate(
        t,
        [0, 0.35, Math.max(0.4, welcomeDurationSec - 0.4), welcomeDurationSec],
        [0, 1, 1, 0],
        { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
      )
    : 0;

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000", overflow: "hidden" }}>
      {/* Background layer */}
      {mediaUrl && layoutMode === "blur_wide" ? (
        <AbsoluteFill
          style={{
            filter: "blur(26px) brightness(0.48)",
            transform: "scale(1.12)",
          }}
        >
          <OffthreadVideo
            src={mediaUrl}
            muted
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Crisp 1080p60 Foreground layer (zero bilinear zoompan distortion) */}
      {mediaUrl ? (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            filter: isBwActive ? "grayscale(1) contrast(1.12)" : "none",
          }}
        >
          <div
            style={{
              width: "100%",
              height: layoutMode === "victor_crop" ? "94%" : 680,
              overflow: "hidden",
              borderRadius: layoutMode === "blur_wide" ? 18 : 0,
              boxShadow:
                layoutMode === "blur_wide"
                  ? "0 20px 60px rgba(0,0,0,0.75)"
                  : "none",
            }}
          >
            <OffthreadVideo
              src={mediaUrl}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                transform: `scale(${zoom}) translate(${txPercent}%, ${tyPercent}%)`,
                transformOrigin: "center center",
              }}
            />
          </div>
        </AbsoluteFill>
      ) : null}

      {/* Brief Welcome Title */}
      {welcomeTitle && titleOpacity > 0.01 ? (
        <div
          style={{
            position: "absolute",
            top: 230,
            left: 48,
            right: 48,
            textAlign: "center",
            opacity: titleOpacity,
            fontFamily: "Arial, Helvetica, sans-serif",
            fontWeight: 900,
            fontSize: 54,
            color: "#FFFFFF",
            letterSpacing: 0.5,
            WebkitTextStroke: "2px #000000",
            textShadow: "0 4px 16px rgba(0,0,0,0.95)",
          }}
        >
          {welcomeTitle}
        </div>
      ) : null}

      {/* Climax-only Emotion Subtitles with spring pop */}
      {subtitleCues.map((cue, idx) => {
        const startFrame = Math.round(cue.startSec * fps);
        const endFrame = Math.round(cue.endSec * fps);
        if (frame < startFrame || frame > endFrame) {
          return null;
        }
        const localFrame = frame - startFrame;
        const popScale = spring({
          frame: localFrame,
          fps,
          config: { damping: 12, stiffness: 220, mass: 0.7 },
          from: 0.82,
          to: 1.0,
        });
        const styleCfg = EMOTION_STYLES[cue.emotion] ?? EMOTION_STYLES.Normal;

        return (
          <div
            key={`${cue.startSec}-${idx}`}
            style={{
              position: "absolute",
              bottom: 390,
              left: 56,
              right: 56,
              textAlign: "center",
              transform: `scale(${popScale})`,
              fontFamily: "Arial, Helvetica, sans-serif",
              fontWeight: 900,
              fontSize: styleCfg.fontSize,
              lineHeight: 1.15,
              color: styleCfg.color,
              textTransform: "uppercase",
              WebkitTextStroke: "3px #000000",
              textShadow: styleCfg.textShadow,
            }}
          >
            {cue.text}
          </div>
        );
      })}

      {/* Frame-accurate SFX tracks */}
      {sfxCues.map((cue, idx) => (
        <Sequence
          key={`${cue.src}-${idx}`}
          from={Math.max(0, Math.round(cue.atSec * fps))}
        >
          <Audio src={staticFile(cue.src)} volume={cue.volume ?? 0.65} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};

export const SwagShortComposition: React.FC = () => {
  return (
    <Composition
      id="SwagShort"
      component={SwagShortComponent}
      durationInFrames={600}
      fps={60}
      width={1080}
      height={1920}
      calculateMetadata={calculateMetadata}
      defaultProps={{
        videoSrc: "",
        durationSec: 10,
        layoutMode: "blur_wide",
        welcomeTitle: "Quando o Cho Erra a Ult",
        welcomeDurationSec: 4.0,
        cameraKeyframes: [
          { t: 0, x: 0.5, y: 0.5, zoom: 1.0 },
          { t: 5, x: 0.8, y: 0.5, zoom: 1.35 },
          { t: 8, x: 0.5, y: 0.5, zoom: 1.0 },
        ],
        subtitleCues: [
          {
            startSec: 4.5,
            endSec: 7.5,
            text: "Eu, eu, eu... Ah, mordi o errado!",
            emotion: "ErroSusto",
          },
        ],
        sfxCues: [],
      }}
    />
  );
};
