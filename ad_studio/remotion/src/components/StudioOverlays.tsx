import React from "react";
import {
  Audio,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { AudioAssets, CaptionChunk } from "../types";

export const StudioHeadline: React.FC<{
  text: string;
  startFrame: number;
  endFrame: number;
  darkText?: boolean;
}> = ({ text, startFrame, endFrame, darkText = true }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (frame < startFrame || frame > endFrame) return null;
  const local = frame - startFrame;
  const enter = spring({ frame: local, fps, config: { damping: 16, stiffness: 140 } });
  const exit = interpolate(frame, [endFrame - 10, endFrame], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const blurPx = interpolate(enter, [0, 1], [14, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const translateY = interpolate(enter, [0, 1], [-28, 0]);

  return (
    <div
      style={{
        position: "absolute",
        top: 120,
        left: 64,
        right: 64,
        textAlign: "center",
        opacity: enter * exit,
        transform: `translateY(${translateY}px) scale(${0.94 + 0.06 * enter})`,
        filter: `blur(${blurPx}px)`,
        zIndex: 20,
      }}
    >
      <div
        style={{
          display: "inline-block",
          padding: "18px 34px",
          borderRadius: 28,
          background: darkText ? "rgba(255,255,255,0.88)" : "rgba(15,23,42,0.72)",
          backdropFilter: "blur(12px)",
          boxShadow: "0 16px 40px rgba(15,23,42,0.08)",
          border: darkText ? "1px solid rgba(15,23,42,0.07)" : "1px solid rgba(255,255,255,0.16)",
        }}
      >
        <span
          style={{
            fontFamily: "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            fontSize: 54,
            fontWeight: 800,
            letterSpacing: "-0.03em",
            lineHeight: 1.12,
            color: darkText ? "#0F172A" : "#FFFFFF",
          }}
        >
          {text}
        </span>
      </div>
    </div>
  );
};

export const TiltedPhoneShowcase: React.FC<{
  screens: string[];
  startFrame: number;
  endFrame: number;
  side?: "right" | "center";
}> = ({ screens, startFrame, endFrame, side = "right" }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!screens.length || frame < startFrame || frame > endFrame) return null;
  const local = frame - startFrame;
  const total = Math.max(1, endFrame - startFrame);
  const enter = spring({ frame: local, fps, config: { damping: 14, stiffness: 115 } });
  const exit = interpolate(frame, [endFrame - 12, endFrame], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const screenIdx = Math.min(
    screens.length - 1,
    Math.floor((local / total) * screens.length)
  );
  const floatY = Math.sin(local / 14) * 10;
  const slideX = interpolate(enter, [0, 1], [side === "right" ? 260 : 0, 0]);
  const rotateY = side === "right" ? -14 + Math.sin(local / 22) * 3 : Math.sin(local / 24) * 8;

  return (
    <div
      style={{
        position: "absolute",
        top: side === "right" ? 390 : 340,
        right: side === "right" ? 44 : undefined,
        left: side === "center" ? "50%" : undefined,
        transform:
          side === "center"
            ? `translateX(-50%) translateY(${floatY}px) perspective(1200px) rotateY(${rotateY}deg) rotateX(4deg) scale(${0.88 + 0.12 * enter})`
            : `translateX(${slideX}px) translateY(${floatY}px) perspective(1200px) rotateY(${rotateY}deg) rotateX(4deg) scale(${0.86 + 0.14 * enter})`,
        opacity: enter * exit,
        zIndex: 18,
      }}
    >
      <div
        style={{
          width: side === "center" ? 480 : 410,
          height: side === "center" ? 980 : 840,
          borderRadius: 56,
          padding: 14,
          background: "linear-gradient(145deg, #1E293B 0%, #0F172A 100%)",
          boxShadow: "0 36px 80px rgba(15,23,42,0.24), 0 8px 20px rgba(15,23,42,0.12)",
          border: "2px solid rgba(255,255,255,0.22)",
          position: "relative",
        }}
      >
        {/* Dynamic Island */}
        <div
          style={{
            position: "absolute",
            top: 24,
            left: "50%",
            transform: "translateX(-50%)",
            width: 112,
            height: 28,
            borderRadius: 20,
            background: "#020617",
            zIndex: 5,
          }}
        />
        <div
          style={{
            width: "100%",
            height: "100%",
            borderRadius: 44,
            overflow: "hidden",
            background: "#FFFFFF",
          }}
        >
          <Img
            src={staticFile(screens[screenIdx])}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </div>
      </div>
    </div>
  );
};

export const KineticCaptions: React.FC<{
  captions: CaptionChunk[];
  lightBg?: boolean;
}> = ({ captions, lightBg = true }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const nowSec = frame / fps;

  const active = captions.find((c) => nowSec >= c.start && nowSec <= c.end);
  if (!active) return null;

  return (
    <div
      style={{
        position: "absolute",
        bottom: 240,
        left: 56,
        right: 56,
        display: "flex",
        justifyContent: "center",
        zIndex: 25,
      }}
    >
      <div
        style={{
          padding: "16px 30px",
          borderRadius: 24,
          background: lightBg ? "rgba(255,255,255,0.92)" : "rgba(15,23,42,0.78)",
          backdropFilter: "blur(10px)",
          boxShadow: "0 14px 36px rgba(15,23,42,0.12)",
          border: lightBg ? "1px solid rgba(15,23,42,0.08)" : "1px solid rgba(255,255,255,0.14)",
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          gap: "10px 14px",
        }}
      >
        {active.words.map((w, idx) => {
          const isSpoken = nowSec >= w.start && nowSec <= w.end + 0.08;
          return (
            <span
              key={`${w.word}-${idx}`}
              style={{
                fontFamily: "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
                fontSize: 44,
                fontWeight: 800,
                letterSpacing: "-0.02em",
                color: isSpoken ? "#059669" : lightBg ? "#0F172A" : "#FFFFFF",
                transform: isSpoken ? "scale(1.07)" : "scale(1)",
                transition: "transform 80ms ease-out",
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};

export const TypingCommentCta: React.FC<{
  keyword: string;
  startFrame: number;
}> = ({ keyword, startFrame }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (frame < startFrame) return null;
  const local = frame - startFrame;
  const pop = spring({ frame: local, fps, config: { damping: 14, stiffness: 150 } });
  const typedCount = Math.min(keyword.length, Math.floor(local / 3));
  const typed = keyword.slice(0, typedCount);
  const cursorVisible = Math.floor(local / 8) % 2 === 0;

  return (
    <div
      style={{
        position: "absolute",
        bottom: 92,
        left: 72,
        right: 72,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 14,
        opacity: pop,
        transform: `translateY(${interpolate(pop, [0, 1], [36, 0])}px) scale(${0.92 + 0.08 * pop})`,
        zIndex: 30,
      }}
    >
      <div
        style={{
          fontFamily: "Inter, -apple-system, sans-serif",
          fontSize: 28,
          fontWeight: 700,
          letterSpacing: "0.08em",
          textTransform: "uppercase",
          color: "#059669",
        }}
      >
        COMMENT BELOW FOR FREE ACCESS
      </div>
      <div
        style={{
          width: "100%",
          maxWidth: 740,
          padding: "22px 34px",
          borderRadius: 999,
          background: "#0F172A",
          color: "#FFFFFF",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          boxShadow: "0 20px 50px rgba(15,23,42,0.28)",
          border: "2px solid rgba(16,185,129,0.45)",
        }}
      >
        <span
          style={{
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 44,
            fontWeight: 800,
            letterSpacing: "-0.01em",
          }}
        >
          {typed}
          <span style={{ opacity: cursorVisible ? 1 : 0, color: "#10B981" }}>|</span>
        </span>
        <span
          style={{
            padding: "10px 24px",
            borderRadius: 999,
            background: "#10B981",
            color: "#022C22",
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 28,
            fontWeight: 800,
          }}
        >
          SEND
        </span>
      </div>
    </div>
  );
};

export const StudioAudioBed: React.FC<{
  audioAssets: AudioAssets;
  showcaseFrame: number;
  featureFrame: number;
  ctaFrame: number;
  bgmVolume?: number;
}> = ({ audioAssets, showcaseFrame, featureFrame, ctaFrame, bgmVolume = 0.065 }) => {
  return (
    <>
      {audioAssets.bgm ? (
        <Audio src={staticFile(audioAssets.bgm)} volume={bgmVolume} loop />
      ) : null}
      {audioAssets.whoosh && showcaseFrame > 5 ? (
        <Sequence from={Math.max(1, showcaseFrame - 4)} durationInFrames={36}>
          <Audio src={staticFile(audioAssets.whoosh)} volume={0.38} />
        </Sequence>
      ) : null}
      {audioAssets.reveal && featureFrame > 10 ? (
        <Sequence from={Math.max(1, featureFrame - 3)} durationInFrames={40}>
          <Audio src={staticFile(audioAssets.reveal)} volume={0.32} />
        </Sequence>
      ) : null}
      {audioAssets.pop && ctaFrame > 10 ? (
        <Sequence from={Math.max(1, ctaFrame)} durationInFrames={30}>
          <Audio src={staticFile(audioAssets.pop)} volume={0.42} />
        </Sequence>
      ) : null}
    </>
  );
};
