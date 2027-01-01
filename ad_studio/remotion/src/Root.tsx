import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { AdStudioProps, DEFAULT_AD_PROPS } from "./types";
import { FounderWhiteAd } from "./compositions/FounderWhiteAd";
import { SisterReelAd } from "./compositions/SisterReelAd";
import { AppleFacelessAd } from "./compositions/AppleFacelessAd";

const calcDuration: CalculateMetadataFunction<AdStudioProps> = ({ props }) => {
  const fps = props.fps || 30;
  const dur = Math.max(4, props.durationSec || 20);
  return {
    durationInFrames: Math.ceil(dur * fps),
    fps,
    width: 1080,
    height: 1920,
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="FounderWhiteAd"
        component={FounderWhiteAd}
        durationInFrames={660}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={DEFAULT_AD_PROPS}
        calculateMetadata={calcDuration}
      />
      <Composition
        id="SisterReelAd"
        component={SisterReelAd}
        durationInFrames={660}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{ ...DEFAULT_AD_PROPS, mode: "sister_reel" }}
        calculateMetadata={calcDuration}
      />
      <Composition
        id="AppleFacelessAd"
        component={AppleFacelessAd}
        durationInFrames={660}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{ ...DEFAULT_AD_PROPS, mode: "apple_faceless" }}
        calculateMetadata={calcDuration}
      />
    </>
  );
};
