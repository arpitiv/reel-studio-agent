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

export const FounderWhiteAd: React.FC<AdStudioProps> = (props) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const hookEndFrame = Math.round(props.beats.hookEndSec * fps);
  const showcaseStartFrame = Math.round(props.beats.showcaseStartSec * fps);
  const featureStartFrame = Math.round(props.beats.featureStartSec * fps);
  const ctaStartFrame = Math.round(props.beats.ctaStartSec * fps);

  // Smooth host left-glide when 3D iPhone enters, then glide back to center for CTA
  const glideIn = spring({
    frame: Math.max(0, frame - showcaseStartFrame),
    fps,
    config: { damping: 18, stiffness: 90 },
  });
  const glideOut = spring({
    frame: Math.max(0, frame - ctaStartFrame),
    fps,
    config: { damping: 18, stiffness: 90 },
  });
  const shiftFactor = Math.max(0, glideIn - glideOut);
  const hostTranslateX = interpolate(shiftFactor, [0, 1], [0, -195]);
  const hostScale = interpolate(shiftFactor, [0, 1], [1.0, 0.94]);

  const featureBadgeIn = spring({
    frame: Math.max(0, frame - featureStartFrame),
    fps,
    config: { damping: 15, stiffness: 120 },
  });
  const showFeaturePills = frame >= featureStartFrame && frame < ctaStartFrame;

  return (
    <AbsoluteFill
      style={{
        background:
          "radial-gradient(circle at 50% 28%, #FFFFFF 0%, #F8FAFC 62%, #EEF2F6 100%)",
        overflow: "hidden",
      }}
    >
      {/* Subtle Pure White Studio top brand pill */}
      <div
        style={{
          position: "absolute",
          top: 46,
          left: "50%",
          transform: "translateX(-50%)",
          padding: "8px 22px",
          borderRadius: 999,
          background: "rgba(255,255,255,0.92)",
          border: "1px solid rgba(15,23,42,0.08)",
          boxShadow: "0 6px 20px rgba(15,23,42,0.06)",
          zIndex: 22,
          display: "flex",
          alignItems: "center",
          gap: 10,
        }}
      >
        <div
          style={{
            width: 12,
            height: 12,
            borderRadius: 999,
            background: "#10B981",
          }}
        />
        <span
          style={{
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 24,
            fontWeight: 800,
            letterSpacing: "0.06em",
            color: "#0F172A",
          }}
        >
          BUTTERFLY · FREE FINANCE ACADEMY
        </span>
      </div>

      {/* Matted Presenter Video Layer */}
      {props.presenterVideo ? (
        <AbsoluteFill
          style={{
            transform: `translateX(${hostTranslateX}px) scale(${hostScale})`,
            transformOrigin: "center bottom",
          }}
        >
          <OffthreadVideo
            src={staticFile(props.presenterVideo)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Opening Blur-to-Sharp Hook Headline */}
      <StudioHeadline
        text={props.hookHeadline}
        startFrame={6}
        endFrame={Math.max(75, hookEndFrame)}
        darkText
      />

      {/* 3D Tilted iPhone Showing Live Butterfly UI */}
      <TiltedPhoneShowcase
        screens={props.screens}
        startFrame={showcaseStartFrame}
        endFrame={Math.max(showcaseStartFrame + 60, ctaStartFrame + 10)}
        side="right"
      />

      {/* Floating Proof Pills on Right/Top during Feature Beat */}
      {showFeaturePills ? (
        <div
          style={{
            position: "absolute",
            top: 230,
            right: 52,
            display: "flex",
            flexDirection: "column",
            gap: 12,
            opacity: featureBadgeIn,
            transform: `translateY(${interpolate(featureBadgeIn, [0, 1], [24, 0])}px)`,
            zIndex: 21,
          }}
        >
          {["17 Modules · 136 Chapters", "Real Market Replay · ₹0"].map((label) => (
            <div
              key={label}
              style={{
                padding: "12px 22px",
                borderRadius: 18,
                background: "rgba(255,255,255,0.94)",
                border: "1px solid rgba(16,185,129,0.28)",
                boxShadow: "0 12px 28px rgba(15,23,42,0.09)",
                fontFamily: "Inter, -apple-system, sans-serif",
                fontSize: 26,
                fontWeight: 800,
                color: "#0F172A",
              }}
            >
              ✓ {label}
            </div>
          ))}
        </div>
      ) : null}

      {/* Word-Synced Captions */}
      <KineticCaptions captions={props.captions} lightBg />

      {/* Auto-Typing Comment CTA */}
      <TypingCommentCta
        keyword={props.ctaKeyword}
        startFrame={Math.min(ctaStartFrame, Math.max(30, durationInFrames - 90))}
      />

      {/* Real Studio SFX + Ducked BGM */}
      <StudioAudioBed
        audioAssets={props.audioAssets}
        showcaseFrame={showcaseStartFrame}
        featureFrame={featureStartFrame}
        ctaFrame={ctaStartFrame}
        bgmVolume={0.06}
      />
    </AbsoluteFill>
  );
};
