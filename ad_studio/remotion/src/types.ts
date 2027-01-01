export interface WordStamp {
  word: string;
  start: number;
  end: number;
}

export interface CaptionChunk {
  text: string;
  start: number;
  end: number;
  words: WordStamp[];
}

export interface SceneBeats {
  hookEndSec: number;
  showcaseStartSec: number;
  featureStartSec: number;
  ctaStartSec: number;
}

export interface AudioAssets {
  whoosh?: string;
  pop?: string;
  chime?: string;
  reveal?: string;
  bgm?: string;
}

export interface AdStudioProps extends Record<string, unknown> {
  mode: "founder_white" | "sister_reel" | "apple_faceless";
  durationSec: number;
  fps: number;
  hookHeadline: string;
  ctaKeyword: string;
  beats: SceneBeats;
  captions: CaptionChunk[];
  presenterVideo: string;
  screens: string[];
  audioAssets: AudioAssets;
  removeBackground: boolean;
}

export const DEFAULT_AD_PROPS: AdStudioProps = {
  mode: "founder_white",
  durationSec: 22,
  fps: 30,
  hookHeadline: "99% Students Still Stuck at Zero",
  ctaKeyword: "Butterfly",
  beats: {
    hookEndSec: 5.5,
    showcaseStartSec: 8.5,
    featureStartSec: 13.5,
    ctaStartSec: 18.0,
  },
  captions: [],
  presenterVideo: "",
  screens: [],
  audioAssets: {},
  removeBackground: true,
};
