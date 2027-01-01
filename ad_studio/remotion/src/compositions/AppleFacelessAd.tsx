import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { slide } from "@remotion/transitions/slide";
import { fade } from "@remotion/transitions/fade";
import { AdStudioProps } from "../types";
import {
  StudioAudioBed,
  TiltedPhoneShowcase,
  TypingCommentCta,
} from "../components/StudioOverlays";

const KineticSlide: React.FC<{
  kicker: string;
  headline: string;
  subline: string;
}> = ({ kicker, headline, subline }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 15, stiffness: 120 } });

  return (
    <AbsoluteFill
      style={{
        background: "radial-gradient(circle at 50% 30%, #FFFFFF 0%, #F5F5F7 100%)",
        justifyContent: "center",
        alignItems: "center",
        padding: 84,
        textAlign: "center",
      }}
    >
      <div
        style={{
          opacity: pop,
          transform: `translateY(${interpolate(pop, [0, 1], [34, 0])}px)`,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 24,
        }}
      >
        <div
          style={{
            padding: "10px 26px",
            borderRadius: 999,
            background: "rgba(16,185,129,0.12)",
            color: "#059669",
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 28,
            fontWeight: 800,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
          }}
        >
          {kicker}
        </div>
        <div
          style={{
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 84,
            fontWeight: 900,
            letterSpacing: "-0.04em",
            lineHeight: 1.06,
            color: "#0F172A",
          }}
        >
          {headline}
        </div>
        <div
          style={{
            fontFamily: "Inter, -apple-system, sans-serif",
            fontSize: 38,
            fontWeight: 500,
            lineHeight: 1.35,
            color: "#475569",
            maxWidth: 820,
          }}
        >
          {subline}
        </div>
      </div>
    </AbsoluteFill>
  );
};

/**
 * AppleFacelessAd — 10110.mp4-style Apple Keynote faceless product showcase.
 */
export const AppleFacelessAd: React.FC<AdStudioProps> = (props) => {
  const { durationInFrames } = useVideoConfig();
  const s1 = Math.max(90, Math.round(durationInFrames * 0.25));
  const s2 = Math.max(120, Math.round(durationInFrames * 0.45));
  const s3 = Math.max(90, durationInFrames - s1 - s2 + 24);

  return (
    <AbsoluteFill style={{ background: "#FFFFFF" }}>
      <TransitionSeries>
        <TransitionSeries.Sequence durationInFrames={s1}>
          <KineticSlide
            kicker="BUTTERFLY · 2027"
            headline={props.hookHeadline}
            subline="No overpriced courses. No fake screenshots. Just real market clarity."
          />
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={slide({ direction: "from-bottom" })}
          timing={linearTiming({ durationInFrames: 12 })}
        />

        <TransitionSeries.Sequence durationInFrames={s2}>
          <AbsoluteFill
            style={{
              background: "radial-gradient(circle at 50% 35%, #FFFFFF 0%, #F1F5F9 100%)",
            }}
          >
            <div
              style={{
                position: "absolute",
                top: 120,
                left: 64,
                right: 64,
                textAlign: "center",
                fontFamily: "Inter, -apple-system, sans-serif",
                fontSize: 60,
                fontWeight: 900,
                letterSpacing: "-0.03em",
                color: "#0F172A",
              }}
            >
              17 Modules · 136 Interactive Chapters
            </div>
            <TiltedPhoneShowcase
              screens={props.screens}
              startFrame={4}
              endFrame={s2 - 2}
              side="center"
            />
          </AbsoluteFill>
        </TransitionSeries.Sequence>

        <TransitionSeries.Transition
          presentation={fade()}
          timing={linearTiming({ durationInFrames: 12 })}
        />

        <TransitionSeries.Sequence durationInFrames={s3}>
          <AbsoluteFill
            style={{
              background: "radial-gradient(circle at 50% 30%, #FFFFFF 0%, #ECFDF5 100%)",
            }}
          >
            <KineticSlide
              kicker="100% FREE FOREVER"
              headline="Start Real Market Skill Today"
              subline="Market Replay · Market Detective · Completion Certificates"
            />
            <TypingCommentCta keyword={props.ctaKeyword} startFrame={16} />
          </AbsoluteFill>
        </TransitionSeries.Sequence>
      </TransitionSeries>

      <StudioAudioBed
        audioAssets={props.audioAssets}
        showcaseFrame={s1}
        featureFrame={Math.round(s1 + s2 * 0.5)}
        ctaFrame={s1 + s2 - 12}
        bgmVolume={0.14}
      />
    </AbsoluteFill>
  );
};
