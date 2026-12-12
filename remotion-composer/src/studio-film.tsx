// The Studio's film (Step 21, Runtime: Remotion): the shots one after another, each fading in over the one before it.
// Its own entry file, so a render loads none of the other compositions. Made by scripts/studio_app/film_assembly.py.
import React from "react";
import {
  AbsoluteFill,
  CalculateMetadataFunction,
  Composition,
  OffthreadVideo,
  Sequence,
  interpolate,
  registerRoot,
  staticFile,
  useCurrentFrame,
} from "remotion";

type Clip = { file: string; start: number; frames: number; fade: number };
type FilmProps = { width: number; height: number; fps: number; clips: Clip[] };

const Shot: React.FC<{ clip: Clip }> = ({ clip }) => {
  const frame = useCurrentFrame();
  const opacity = clip.fade
    ? interpolate(frame, [0, clip.fade], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : 1;
  return (
    <AbsoluteFill style={{ opacity }}>
      <OffthreadVideo muted src={staticFile(clip.file)} style={{ width: "100%", height: "100%" }} />
    </AbsoluteFill>
  );
};

const StudioFilm: React.FC<FilmProps> = ({ clips }) => (
  <AbsoluteFill style={{ backgroundColor: "#000" }}>
    {clips.map((clip) => (
      <Sequence key={clip.file} from={clip.start} durationInFrames={clip.frames}>
        <Shot clip={clip} />
      </Sequence>
    ))}
  </AbsoluteFill>
);

const filmSize: CalculateMetadataFunction<FilmProps> = ({ props }) => {
  const last = props.clips[props.clips.length - 1];
  return { width: props.width, height: props.height, fps: props.fps, durationInFrames: last ? last.start + last.frames : 1 };
};

const Root: React.FC = () => (
  <Composition
    id="StudioFilm"
    component={StudioFilm}
    calculateMetadata={filmSize}
    width={1920}
    height={1080}
    fps={24}
    durationInFrames={1}
    defaultProps={{ width: 1920, height: 1080, fps: 24, clips: [] as Clip[] }}
  />
);

registerRoot(Root);
