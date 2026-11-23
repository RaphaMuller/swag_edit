import React, { useMemo } from "react";
import {
  AbsoluteFill,
  Audio,
  CalculateMetadataFunction,
  Composition,
  Easing,
  Img,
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

export type SubtitleEmotion =
  | "Normal"
  | "ErroSusto"
  | "Felicidade"
  | "Tristeza"
  | "Bravo"
  | "Ironia"
  | "Desconfiado";

export type SubtitleCue = {
  startSec: number;
  endSec: number;
  text: string;
  emotion: SubtitleEmotion;
};

export type WordCue = {
  start: number;
  end: number;
  word: string;
  speaker?: string;
  emotion?: SubtitleEmotion;
};

export type CastMember = {
  name: string;
  color: string;
  avatarClosed: string; // relative path inside studio/public/
  avatarOpen: string; // relative path inside studio/public/
  expressions?: Partial<Record<SubtitleEmotion, string>>;
};

export type StageCue = {
  startSec: number;
  endSec: number;
  speakers: string[];
};

export type SfxCue = {
  src: string; // relative path inside studio/public/
  atSec: number;
  volume?: number; // 0.0 to 1.0
};

export type EndingCard = {
  atSec: number;
  imageSrc: string; // relative path inside studio/public/
  caption?: string;
};

export type SwagShortProps = {
  videoSrc: string;
  durationSec: number;
  layoutMode: "blur_wide" | "victor_crop";
  foregroundHeight?: number; // default 840 in blur_wide (0% stretch via objectFit: cover)
  welcomeTitle?: string;
  welcomeDurationSec?: number;
  cameraKeyframes?: CameraKeyframe[];
  subtitleCues?: SubtitleCue[];
  wordCues?: WordCue[];
  speakerColors?: Record<string, string>;
  cast?: Record<string, CastMember>;
  stageMode?: "active_duo" | "all" | "active_only";
  stageCues?: StageCue[];
  sfxCues?: SfxCue[];
  bwFlash?: { startSec: number; durationSec: number };
  endingCard?: EndingCard;
};

const DEFAULT_SPEAKER_COLORS: Record<string, string> = {
  SPEAKER_00: "#FFFFFF",
  SPEAKER_01: "#4DEEEA",
  SPEAKER_02: "#7CFF6B",
  SPEAKER_03: "#FF9F5A",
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
  Bravo: {
    color: "#FF6B35",
    fontSize: 70,
    textShadow: "0 5px 15px rgba(0,0,0,0.98), 0 0 7px #000000",
  },
  Ironia: {
    color: "#FFE600",
    fontSize: 66,
    textShadow: "0 4px 14px rgba(0,0,0,0.95), 0 0 6px #000000",
  },
  Desconfiado: {
    color: "#D8B4FE",
    fontSize: 64,
    textShadow: "0 4px 14px rgba(0,0,0,0.95), 0 0 6px #000000",
  },
};

function mergeMicroWords(raw: WordCue[], minDurationSec = 0.11): WordCue[] {
  if (raw.length <= 1) {
    return raw;
  }
  const merged: WordCue[] = [];
  for (const curr of raw) {
    const prev = merged[merged.length - 1];
    const currDur = curr.end - curr.start;
    const prevDur = prev ? prev.end - prev.start : 999;
    const sameSpeaker = prev && (prev.speaker ?? "SPEAKER_00") === (curr.speaker ?? "SPEAKER_00");
    const sameEmotion = prev && (prev.emotion ?? "Normal") === (curr.emotion ?? "Normal");
    const closeGap = prev && curr.start - prev.end <= 0.08;

    if (
      prev &&
      sameSpeaker &&
      sameEmotion &&
      closeGap &&
      (prevDur < minDurationSec || currDur < minDurationSec) &&
      prev.word.split(" ").length < 2
    ) {
      merged[merged.length - 1] = {
        ...prev,
        end: curr.end,
        word: `${prev.word} ${curr.word}`,
      };
    } else {
      merged.push(curr);
    }
  }
  return merged;
}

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

function resolveStageSpeakers(
  t: number,
  cast: Record<string, CastMember>,
  stageMode: "active_duo" | "all" | "active_only",
  stageCues: StageCue[],
  words: WordCue[],
  activeSpeaker: string | null,
): string[] {
  const castKeys = Object.keys(cast);
  if (castKeys.length === 0) {
    return [];
  }

  // 1. Explicit manual StageCue takes highest priority
  const matchedCue = stageCues.find((c) => t >= c.startSec && t <= c.endSec);
  if (matchedCue) {
    return matchedCue.speakers.filter((id) => Boolean(cast[id]));
  }

  if (stageMode === "all") {
    return castKeys;
  }

  if (stageMode === "active_only") {
    return activeSpeaker && cast[activeSpeaker] ? [activeSpeaker] : [];
  }

  // "active_duo": show the 2 speakers interacting around current timestamp (+/- 4s window)
  const nearby: string[] = [];
  if (activeSpeaker && cast[activeSpeaker]) {
    nearby.push(activeSpeaker);
  }
  for (const w of words) {
    if (Math.abs(w.start - t) <= 4.0) {
      const spk = w.speaker ?? "SPEAKER_00";
      if (cast[spk] && !nearby.includes(spk)) {
        nearby.push(spk);
      }
    }
    if (nearby.length >= 2) {
      break;
    }
  }
  if (nearby.length === 0) {
    return castKeys.slice(0, 2);
  }
  return nearby.sort();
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
  foregroundHeight = 840,
  welcomeTitle,
  welcomeDurationSec = 4.0,
  cameraKeyframes = [],
  subtitleCues = [],
  wordCues = [],
  speakerColors = DEFAULT_SPEAKER_COLORS,
  cast = {},
  stageMode = "active_duo",
  stageCues = [],
  sfxCues = [],
  bwFlash,
  endingCard,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  const cleanedWords = useMemo(() => mergeMicroWords(wordCues), [wordCues]);

  const activeWord = cleanedWords.find((w) => {
    const sf = Math.round(w.start * fps);
    const ef = Math.max(sf + 3, Math.round(w.end * fps));
    return frame >= sf && frame <= ef;
  });
  const activeSpeaker = activeWord ? (activeWord.speaker ?? "SPEAKER_00") : null;

  const visibleSpeakers = resolveStageSpeakers(
    t,
    cast,
    stageMode,
    stageCues,
    cleanedWords,
    activeSpeaker,
  );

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
      {/* GPU-optimized Background layer (360x640 scaled 3x = 9x fewer blur pixels) */}
      {mediaUrl && layoutMode === "blur_wide" ? (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: 360,
              height: 640,
              transform: "scale(3.15)",
              filter: "blur(9px) brightness(0.45)",
              willChange: "transform",
            }}
          >
            <OffthreadVideo
              src={mediaUrl}
              muted
              style={{ width: "100%", height: "100%", objectFit: "cover" }}
            />
          </div>
        </AbsoluteFill>
      ) : null}

      {/* Crisp 1080p60 Foreground layer (840px height = taller without stretching) */}
      {mediaUrl ? (
        <AbsoluteFill
          style={{
            justifyContent: "center",
            alignItems: "center",
            paddingBottom: visibleSpeakers.length > 0 ? 120 : 0,
            filter: isBwActive ? "grayscale(1) contrast(1.12)" : "none",
          }}
        >
          <div
            style={{
              width: "100%",
              height: layoutMode === "victor_crop" ? "94%" : foregroundHeight,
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
              volume={(f) => (endingCard && f / fps >= endingCard.atSec ? 0 : 1)}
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
            top: 170,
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

      {/* Dynamic PNGTuber Stage (1, 2, or 3 talking characters with open/closed mouth) */}
      {visibleSpeakers.length > 0 && !(endingCard && t >= endingCard.atSec) ? (
        <div
          style={{
            position: "absolute",
            bottom: 130,
            left: 40,
            right: 40,
            display: "flex",
            justifyContent: "space-around",
            alignItems: "flex-end",
            gap: 24,
          }}
        >
          {visibleSpeakers.map((spkId) => {
            const member = cast[spkId];
            if (!member) {
              return null;
            }
            const isTalking = activeSpeaker === spkId;
            const currentEmotion = isTalking ? activeWord?.emotion : undefined;
            const exprImg =
              currentEmotion && currentEmotion !== "Normal"
                ? member.expressions?.[currentEmotion]
                : undefined;
            // Alternate mouth open/closed every 5 frames while speaking; use expression sprite on emotional cues
            const mouthOpen = isTalking && Math.floor(frame / 5) % 2 === 0;
            const avatarSrc = exprImg
              ? exprImg
              : mouthOpen
                ? member.avatarOpen
                : member.avatarClosed;
            const talkStartFrame = activeWord
              ? Math.round(activeWord.start * fps)
              : frame;
            const bounce = isTalking
              ? spring({
                  frame: Math.max(0, frame - talkStartFrame),
                  fps,
                  config: { damping: 10, stiffness: 260, mass: 0.6 },
                  from: 0.96,
                  to: 1.07,
                })
              : 0.94;

            return (
              <div
                key={spkId}
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  gap: 8,
                  transform: `scale(${bounce}) translateY(${isTalking ? -10 : 0}px)`,
                  filter: isTalking ? "brightness(1.05)" : "brightness(0.58)",
                }}
              >
                <Img
                  src={staticFile(avatarSrc)}
                  style={{
                    width: visibleSpeakers.length >= 3 ? 210 : 250,
                    height: visibleSpeakers.length >= 3 ? 210 : 250,
                    objectFit: "contain",
                    filter: isTalking
                      ? `drop-shadow(0 0 18px ${member.color})`
                      : "drop-shadow(0 8px 16px rgba(0,0,0,0.8))",
                  }}
                />
                <div
                  style={{
                    fontFamily: "Arial, Helvetica, sans-serif",
                    fontWeight: 800,
                    fontSize: 28,
                    color: member.color,
                    textShadow: "0 2px 8px #000000",
                    letterSpacing: 0.5,
                  }}
                >
                  {member.name}
                </div>
              </div>
            );
          })}
        </div>
      ) : null}

      {/* 1-Word-at-a-Time Frame-Exact Subtitles with Speaker Color */}
      {cleanedWords.length > 0 && !(endingCard && t >= endingCard.atSec)
        ? cleanedWords.map((w, idx) => {
            const startFrame = Math.round(w.start * fps);
            const endFrame = Math.max(startFrame + 3, Math.round(w.end * fps));
            if (frame < startFrame || frame > endFrame) {
              return null;
            }
            const localFrame = frame - startFrame;
            const popScale = spring({
              frame: localFrame,
              fps,
              config: { damping: 12, stiffness: 280, mass: 0.55 },
              from: 0.78,
              to: 1.0,
            });
            const spkKey = w.speaker ?? "SPEAKER_00";
            const castColor = cast[spkKey]?.color ?? speakerColors[spkKey] ?? "#FFFFFF";
            const emotionOverride = w.emotion ? EMOTION_STYLES[w.emotion] : undefined;
            const wordColor =
              emotionOverride && w.emotion !== "Normal" ? emotionOverride.color : castColor;
            const fontSize = w.emotion === "ErroSusto" ? 94 : 82;

            return (
              <div
                key={`${w.start}-${idx}`}
                style={{
                  position: "absolute",
                  bottom: visibleSpeakers.length > 0 ? 450 : 410,
                  left: 48,
                  right: 48,
                  textAlign: "center",
                  transform: `scale(${popScale})`,
                  fontFamily: "Arial, Helvetica, sans-serif",
                  fontWeight: 900,
                  fontSize,
                  lineHeight: 1.05,
                  color: wordColor,
                  textTransform: "uppercase",
                  WebkitTextStroke: "4px #000000",
                  textShadow: "0 6px 20px rgba(0,0,0,0.98)",
                }}
              >
                {w.word}
              </div>
            );
          })
        : subtitleCues.map((cue, idx) => {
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

      {/* Ending Reaction Card */}
      {endingCard && t >= endingCard.atSec ? (
        <AbsoluteFill
          style={{
            backgroundColor: "rgba(0,0,0,0.72)",
            justifyContent: "center",
            alignItems: "center",
          }}
        >
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 28,
              transform: `scale(${spring({
                frame: frame - Math.round(endingCard.atSec * fps),
                fps,
                config: { damping: 11, stiffness: 240, mass: 0.6 },
                from: 0.72,
                to: 1.0,
              })})`,
            }}
          >
            <Img
              src={staticFile(endingCard.imageSrc)}
              style={{
                width: 760,
                borderRadius: 24,
                border: "8px solid #FFFFFF",
                boxShadow: "0 20px 60px rgba(0,0,0,0.9)",
              }}
            />
            {endingCard.caption ? (
              <div
                style={{
                  fontFamily: "Arial, Helvetica, sans-serif",
                  fontWeight: 900,
                  fontSize: 84,
                  color: "#FF3B3B",
                  textTransform: "uppercase",
                  WebkitTextStroke: "3px #000000",
                  textShadow: "0 6px 20px rgba(0,0,0,0.98)",
                }}
              >
                {endingCard.caption}
              </div>
            ) : null}
          </div>
        </AbsoluteFill>
      ) : null}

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
        foregroundHeight: 840,
        welcomeTitle: "Quando o Cho Erra a Ult",
        welcomeDurationSec: 4.0,
        stageMode: "active_duo",
        cameraKeyframes: [
          { t: 0, x: 0.5, y: 0.5, zoom: 1.0 },
        ],
        subtitleCues: [],
        wordCues: [],
        sfxCues: [],
      }}
    />
  );
};
