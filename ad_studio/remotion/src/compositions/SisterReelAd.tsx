import React from "react";
import {
  AbsoluteFill,
  OffthreadVideo,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { AdStudioProps } from "../types";
import {
  KineticCaptions,
  StudioAudioBed,
  StudioHeadline,
  TiltedPhoneShowcase,
  TypingCommentCta,
} from "../components/StudioOverlays";

/**
 * SisterReelAd — Clean Creator Promo Reel tailored for Arpit's sister.
 * Supports both Pure White Studio (remove_background=true) and original room with warm studio polish.
 */
export const SisterReelAd: React.FC<AdStudioProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const hookEndFrame = Math.round(props.beats.hookEndSec * fps);
  const showcaseStartFrame = Math.round(props.beats.showcaseStartSec * fps);
  const featureStartFrame = Math.round(props.beats.featureStartSec * fps);
  const ctaStartFrame = Math.round(props.beats.ctaStartSec * fps);

  // Subtle slow cinematic push-in (1.0 -> 1.04) for lively creator feel
  const gentleZoom = interpolate(frame, [0, durationInFrames], [1.0, 1.045], {
    extrapolateRight: "clamp",
  });
  const cardPop = spring({
    frame: Math.max(0, frame - featureStartFrame),
    fps,
    config: { damping: 14, stiffness: 130 },
  });

  return (
    <AbsoluteFill style={{ background: "#F8FAFC", overflow: "hidden" }}>
      {props.presenterVideo ? (
        <AbsoluteFill style={{ transform: `scale(${gentleZoom})` }}>
          <OffthreadVideo
            src={staticFile(props.presenterVideo)}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Soft top/bottom readability vignette when keeping original room */}
      {!props.removeBackground ? (
        <AbsoluteFill
          style={{
            background:
              "linear-gradient(180deg, rgba(15,23,42,0.28) 0%, rgba(15,23,42,0) 24%, rgba(15,23,42,0) 68%, rgba(15,23,42,0.46) 100%)",
            pointerEvents: "none",
          }}
        />
      ) : null}

      <StudioHeadline
        text={props.hookHeadline}
        startFrame={6}
        endFrame={Math.max(75, hookEndFrame)}
        darkText={props.removeBackground}
      />

      {/* Compact Live App Preview Card on Right during Showcase */}
      {props.screens.length > 0 && frame >= showcaseStartFrame && frame < ctaStartFrame ? (
        <TiltedPhoneShowcase
          screens={props.screens}
          startFrame={showcaseStartFrame}
          endFrame={ctaStartFrame}
          side="right"
        />
      ) : null}

      {/* Floating Creator Highlight Badge */}
      {frame >= featureStartFrame && frame < ctaStartFrame ? (
        <div
          style={{
            position: "absolute",
            top: 230,
            left: 56,
            opacity: cardPop,
            transform: `translateY(${interpolate(cardPop, [0, 1], [20, 0])}px)`,
            padding: "14px 24px",
            borderRadius: 20,
            background: "rgba(255,255,255,0.94)",
            boxShadow: "0 14px 34px rgba(15,23,42,0.14)",
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 28,
            fontWeight: 800,
            color: "#0F172A",
            zIndex: 22,
          }}
        >
          ✨ 100% Free · Step-by-Step
        </div>
      ) : null}

      <KineticCaptions captions={props.captions} lightBg={props.removeBackground} />

      <TypingCommentCta
        keyword={props.ctaKeyword}
        startFrame={Math.min(ctaStartFrame, Math.max(30, durationInFrames - 90))}
      />

      <StudioAudioBed
        audioAssets={props.audioAssets}
        showcaseFrame={showcaseStartFrame}
        featureFrame={featureStartFrame}
        ctaFrame={ctaStartFrame}
        bgmVolume={0.07}
      />
    </AbsoluteFill>
  );
};
