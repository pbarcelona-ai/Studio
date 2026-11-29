import React from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
} from "remotion";
import type { CalculateMetadataFunction } from "remotion";

type GuideLine = {
  text: string;
  audioSrc: string;
  startFrame: number;
  durationFrames: number;
};

type GuideSegment = {
  id: string;
  kind: "intro" | "step" | "outro";
  n?: number;
  phase: string;
  title: string;
  visual: string;
  you: string;
  studio: string;
  handoff: string;
  craft: string;
  startFrame: number;
  durationFrames: number;
  lines: GuideLine[];
};

export type StudioFilmGuideProps = {
  segments: GuideSegment[];
};

const C = {
  paper: "#F3EDE2",
  surface: "#FBF8F2",
  ink: "#1B1A17",
  muted: "#6B655B",
  red: "#C8402F",
  teal: "#2F5D62",
  brass: "#B88A3B",
  pale: "#E6D9C3",
};

const ease = Easing.bezier(0.2, 0, 0, 1);

const StepTrack: React.FC<{ active: number }> = ({ active }) => {
  const phases = [
    { start: 1, end: 6, color: C.red, name: "STORY" },
    { start: 7, end: 11, color: C.teal, name: "WORLD" },
    { start: 12, end: 13, color: C.brass, name: "CAMERA" },
    { start: 14, end: 16, color: C.red, name: "SOUND" },
    { start: 17, end: 19, color: C.teal, name: "MOTION" },
    { start: 20, end: 22, color: C.brass, name: "FINISH" },
  ];
  const progress = interpolate(active, [0, 22], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <div style={{ position: "absolute", left: 140, right: 140, bottom: 76, height: 48 }}>
      <div style={{ height: 3, background: C.pale, position: "absolute", top: 8, left: 0, right: 0 }} />
      <div style={{ height: 3, width: `${progress * 100}%`, background: C.red, position: "absolute", top: 8, left: 0 }} />
      {phases.map((p) => {
        const x = ((p.start - 1) / 21) * 100;
        const center = ((p.start + p.end - 2) / 42) * 100;
        const lit = active >= p.start;
        return (
          <React.Fragment key={p.name}>
            <div style={{ position: "absolute", left: `${x}%`, top: 2, width: 14, height: 14, borderRadius: 8, background: lit ? p.color : C.pale, border: `2px solid ${C.paper}` }} />
            <div style={{ position: "absolute", left: `${center}%`, top: 20, transform: "translateX(-50%)", color: C.muted, font: "700 14px/1 Arial, sans-serif", letterSpacing: 2 }}>{p.name}</div>
          </React.Fragment>
        );
      })}
      <div style={{ position: "absolute", left: `${progress * 100}%`, top: -1, width: 18, height: 18, borderRadius: 10, background: C.brass, border: `3px solid ${C.surface}`, boxShadow: "0 2px 6px #1b1a1722", transform: "translateX(-50%)" }} />
    </div>
  );
};

const Watch: React.FC<{ frame: number; x?: number; y?: number; size?: number }> = ({ frame, x = 0, y = 0, size = 180 }) => {
  const second = (frame / 30) % 60;
  const minute = (frame / (30 * 60)) % 60;
  return (
    <g transform={`translate(${x} ${y})`}>
      <circle r={size / 2} fill={C.brass} />
      <circle r={size / 2 - 9} fill={C.surface} stroke={C.ink} strokeWidth={3} />
      <circle r={size / 2 - 21} fill="none" stroke={C.pale} strokeWidth={1.5} />
      {Array.from({ length: 12 }, (_, i) => (
        <line key={i} x1="0" y1={-size / 2 + 23} x2="0" y2={-size / 2 + 32} stroke={C.ink} strokeWidth={i % 3 === 0 ? 3 : 1.5} transform={`rotate(${i * 30})`} />
      ))}
      <line x1="0" y1="8" x2="0" y2={-size * 0.27} stroke={C.ink} strokeWidth={5} strokeLinecap="round" transform={`rotate(${minute * 6})`} />
      <line x1="0" y1="10" x2="0" y2={-size * 0.38} stroke={C.red} strokeWidth={2} strokeLinecap="round" transform={`rotate(${second * 6})`} />
      <circle r="5" fill={C.red} />
      <path d={`M 0 ${-size / 2} C -8 ${-size / 2 - 24} 12 ${-size / 2 - 34} 4 ${-size / 2 - 50}`} fill="none" stroke={C.brass} strokeWidth={10} strokeLinecap="round" />
      <circle cy={-size / 2 - 48} r={8} fill={C.brass} />
    </g>
  );
};

const Gear: React.FC<{ x: number; y: number; r: number; rotation: number; color?: string }> = ({ x, y, r, rotation, color = C.brass }) => (
  <g transform={`translate(${x} ${y}) rotate(${rotation})`}>
    <circle r={r} fill="none" stroke={color} strokeWidth={r * 0.19} strokeDasharray={`${r * 0.35} ${r * 0.15}`} />
    <circle r={r * 0.52} fill={C.surface} stroke={C.ink} strokeWidth={2} />
    <circle r={r * 0.17} fill={color} />
  </g>
);

const PaperCard: React.FC<{ x: number; y: number; w: number; h: number; label: string; accent?: string; tilt?: number }> = ({ x, y, w, h, label, accent = C.red, tilt = 0 }) => (
  <g transform={`translate(${x} ${y}) rotate(${tilt})`}>
    <rect x={5} y={7} width={w} height={h} rx={8} fill="#1B1A1715" />
    <rect width={w} height={h} rx={8} fill={C.surface} stroke={C.ink} strokeWidth={2} />
    <path d={`M 14 26 H ${w - 14}`} stroke={accent} strokeWidth={5} strokeLinecap="round" />
    <path d={`M 14 44 H ${w - 24}`} stroke={C.pale} strokeWidth={4} strokeLinecap="round" />
    <path d={`M 14 58 H ${w - 38}`} stroke={C.pale} strokeWidth={4} strokeLinecap="round" />
    <text x={14} y={h - 14} fill={C.ink} fontSize={16} fontWeight={700} fontFamily="Arial, sans-serif">{label}</text>
  </g>
);

const PersonScale: React.FC<{ x: number; ground: number; height: number; color?: string }> = ({ x, ground, height, color = C.teal }) => (
  <g transform={`translate(${x} ${ground - height}) scale(${height / 170})`} fill={color} stroke={C.ink} strokeWidth={3} strokeLinejoin="round">
    <circle cx="0" cy="17" r="15" />
    <path d="M -12 34 Q -23 44 -22 75 L -18 118 L -36 164 L -25 169 L 0 128 L 19 170 L 31 164 L 18 115 L 24 72 Q 25 43 12 34 Z" />
    <path d="M -16 49 L -38 95 M 16 49 L 37 94" fill="none" strokeWidth="10" strokeLinecap="round" />
  </g>
);

const RoomBox: React.FC<{ x: number; y: number; w: number; h: number }> = ({ x, y, w, h }) => (
  <g>
    <path d={`M ${x} ${y + 40} L ${x + w * 0.28} ${y} L ${x + w} ${y} L ${x + w * 0.72} ${y + 40} Z`} fill="#E8DDCB" stroke={C.ink} strokeWidth={3} />
    <path d={`M ${x} ${y + 40} L ${x} ${y + h} L ${x + w * 0.72} ${y + h} L ${x + w * 0.72} ${y + 40} Z`} fill="#F7F1E6" stroke={C.ink} strokeWidth={3} />
    <path d={`M ${x + w * 0.72} ${y + 40} L ${x + w} ${y} L ${x + w} ${y + h * 0.72} L ${x + w * 0.72} ${y + h} Z`} fill="#DED1BB" stroke={C.ink} strokeWidth={3} />
    <rect x={x + 36} y={y + 70} width={w * 0.22} height={h * 0.36} fill="#D9E5E0" stroke={C.teal} strokeWidth={4} />
    <path d={`M ${x + 24} ${y + h * 0.72} H ${x + w * 0.66}`} stroke={C.brass} strokeWidth={12} />
    <path d={`M ${x + w * 0.45} ${y + 26} V ${y + h + 18}`} stroke={C.red} strokeDasharray="9 8" strokeWidth={2} />
  </g>
);

const Wave: React.FC<{ x: number; y: number; w: number; color: string; seed: number }> = ({ x, y, w, color, seed }) => {
  const points = Array.from({ length: 44 }, (_, i) => {
    const px = x + (i / 43) * w;
    const py = y + Math.sin(i * 1.27 + seed) * (8 + ((i * 13 + seed * 7) % 19));
    return `${px.toFixed(1)},${py.toFixed(1)}`;
  }).join(" ");
  return <polyline points={points} fill="none" stroke={color} strokeWidth={4} strokeLinecap="round" strokeLinejoin="round" />;
};

const Art: React.FC<{ visual: string; frame: number; n: number; isIntro: boolean }> = ({ visual, frame, n, isIntro }) => {
  const rotation = frame * 0.45;
  const intro = isIntro;
  const compact = visual === "beats" || visual === "chapters" || visual === "coverage" || visual === "screenplay" || visual === "source";
  const cx = 880;
  const cy = 405;
  return (
    <svg viewBox="0 0 1320 620" width="100%" height="100%" role="img" aria-label={`${visual} workflow illustration`}>
      <defs>
        <filter id="paper-shadow" x="-20%" y="-20%" width="140%" height="150%">
          <feDropShadow dx="0" dy="10" stdDeviation="10" floodColor="#1B1A17" floodOpacity="0.11" />
        </filter>
        <pattern id="paper-lines" width="18" height="18" patternUnits="userSpaceOnUse">
          <path d="M0 17.5 H18" stroke="#1B1A17" strokeOpacity="0.025" />
        </pattern>
      </defs>
      <rect x="14" y="12" width="1292" height="596" rx="26" fill={C.surface} stroke="#D8CCB8" strokeWidth="2" filter="url(#paper-shadow)" />
      <rect x="14" y="12" width="1292" height="596" rx="26" fill="url(#paper-lines)" />
      <path d="M 75 525 C 265 480 393 528 520 498 S 803 460 935 493 S 1125 542 1250 491" fill="none" stroke={C.pale} strokeWidth="3" strokeDasharray="8 12" />

      {intro ? (
        <>
          <g transform="translate(440 300)" filter="url(#paper-shadow)">
            <rect x="-155" y="-112" width="310" height="225" rx="12" fill={C.pale} stroke={C.ink} strokeWidth="3" />
            <path d="M -119 -72 H 113 M -119 -42 H 85 M -119 -12 H 104" stroke="#BDB19E" strokeWidth="7" strokeLinecap="round" />
            <text x="-119" y="61" fill={C.ink} fontSize="27" fontWeight={700} fontFamily="Arial, sans-serif">FILM PROJECT</text>
            <text x="-119" y="91" fill={C.muted} fontSize="18" fontFamily="Arial, sans-serif">four-minute documentary</text>
          </g>
          <path d="M 604 300 H 772" stroke={C.red} strokeWidth="5" strokeDasharray="9 9" />
          <path d="M 772 300 l -20 -13 v 26 Z" fill={C.red} />
          <g transform={`translate(980 300) rotate(${Math.sin(frame / 70) * 2})`} filter="url(#paper-shadow)">
            <Watch frame={frame} size={230} />
          </g>
          <Gear x={840} y={452} r={38} rotation={-rotation} />
          <Gear x={1110} y={195} r={30} rotation={rotation} color={C.teal} />
          <text x="390" y="490" textAnchor="middle" fill={C.muted} fontSize="20" fontFamily="Arial, sans-serif">THE SOURCE</text>
          <text x="980" y="490" textAnchor="middle" fill={C.muted} fontSize="20" fontFamily="Arial, sans-serif">THE FILM</text>
        </>
      ) : compact ? (
        <>
          <PaperCard x={260} y={158} w={260} h={260} label={visual === "source" ? "SOURCE" : "BEATS"} accent={C.red} tilt={-4} />
          <PaperCard x={550} y={200} w={250} h={245} label={visual === "chapters" ? "SCENES" : "SCRIPT"} accent={C.teal} tilt={2} />
          <PaperCard x={833} y={150} w={250} h={255} label={visual === "coverage" ? "PROMISE" : "SHOTS"} accent={C.brass} tilt={-1} />
          <path d="M 510 298 H 540 M 790 298 H 823" stroke={C.red} strokeWidth="4" />
          <path d="M 540 298 l -12 -9 v 18 Z M 823 298 l -12 -9 v 18 Z" fill={C.red} />
          <g transform={`translate(1105 428) scale(.58)`}><Watch frame={frame} size={150} /></g>
          <text x="640" y="500" textAnchor="middle" fill={C.muted} fontSize="20" fontFamily="Arial, sans-serif">ONE SOURCE OF TRUTH</text>
        </>
      ) : visual === "cast" || visual === "turnaround" || visual === "sets" ? (
        <>
          <RoomBox x={320} y={142} w={620} h={335} />
          <PersonScale x={620} ground={465} height={230} />
          <g transform={`translate(810 456) scale(${10 / 110})`}><Watch frame={frame} size={110} /></g>
          <line x1="260" y1="465" x2="1030" y2="465" stroke={C.ink} strokeWidth="2" />
          <line x1="260" y1="205" x2="260" y2="465" stroke={C.red} strokeWidth="3" strokeDasharray="6 7" />
          <path d="M 248 215 H 272 M 248 455 H 272" stroke={C.red} strokeWidth="3" />
          <text x="242" y="335" textAnchor="end" fill={C.red} fontSize="20" fontWeight={700} fontFamily="Arial, sans-serif">1.7 m</text>
          <text x="788" y="490" fill={C.ink} fontSize="18" fontFamily="Arial, sans-serif">7 cm actual</text>
          <circle cx="1058" cy="275" r="72" fill={C.surface} stroke={C.brass} strokeWidth="5" />
          <g transform={`translate(1058 275) scale(.78)`}><Watch frame={frame} size={110} /></g>
          <path d="M 817 450 C 900 433 946 371 1003 326" fill="none" stroke={C.red} strokeWidth="3" strokeDasharray="7 7" />
          <text x="1058" y="374" textAnchor="middle" fill={C.muted} fontSize="15" fontWeight={700} letterSpacing="2" fontFamily="Arial, sans-serif">MACRO DETAIL · 8×</text>
          <PaperCard x={1110} y={142} w={150} h={202} label={visual === "sets" ? "SET PLATE" : visual === "cast" ? "SCALE CARD" : "TURNAROUND"} accent={C.teal} />
        </>
      ) : visual === "voice" || visual === "dialogue" || visual === "sound" || visual === "mix" ? (
        <>
          <g transform="translate(355 300)" filter="url(#paper-shadow)">
            <rect x="-100" y="-155" width="200" height="310" rx="95" fill={C.pale} stroke={C.ink} strokeWidth="3" />
            <rect x="-58" y="-104" width="116" height="162" rx="58" fill={C.surface} stroke={C.teal} strokeWidth="4" />
            <path d="M -79 20 Q -79 123 0 123 Q 79 123 79 20 M 0 123 V 169 M -53 169 H 53" fill="none" stroke={C.ink} strokeWidth="7" strokeLinecap="round" />
          </g>
          <Wave x={535} y={250} w={570} color={C.red} seed={n} />
          <Wave x={535} y={335} w={570} color={C.teal} seed={n + 4} />
          <Wave x={535} y={420} w={570} color={C.brass} seed={n + 9} />
          <text x="535" y="220" fill={C.muted} fontSize="17" fontWeight={700} letterSpacing="2" fontFamily="Arial, sans-serif">DIALOGUE</text>
          <text x="535" y="305" fill={C.muted} fontSize="17" fontWeight={700} letterSpacing="2" fontFamily="Arial, sans-serif">FOLEY</text>
          <text x="535" y="390" fill={C.muted} fontSize="17" fontWeight={700} letterSpacing="2" fontFamily="Arial, sans-serif">SCORE</text>
          {visual === "mix" && <circle cx={1050} cy={175} r={62} fill={C.surface} stroke={C.brass} strokeWidth={5} />}
          {visual === "mix" && <text x={1050} y={184} textAnchor="middle" fill={C.ink} fontSize={25} fontWeight={700} fontFamily="Arial, sans-serif">-16</text>}
        </>
      ) : visual === "timeline" || visual === "export" || visual === "polish" ? (
        <>
          <rect x="245" y="145" width="840" height="350" rx="22" fill="#EEE5D6" stroke={C.ink} strokeWidth="3" />
          <text x="280" y="190" fill={C.ink} fontSize="19" fontWeight={700} letterSpacing="2" fontFamily="Arial, sans-serif">{visual === "export" ? "MASTER REVIEW" : visual === "polish" ? "SPEECH TO FACE" : "EDIT TIMELINE"}</text>
          {[
            { y: 242, label: "PICTURE", color: C.teal },
            { y: 310, label: "VOICE", color: C.red },
            { y: 378, label: "SFX", color: C.brass },
            { y: 446, label: "SCORE", color: "#7A6E62" },
          ].map((row, i) => (
            <g key={row.label}>
              <text x="280" y={row.y + 21} fill={C.muted} fontSize="15" fontWeight={700} fontFamily="Arial, sans-serif">{row.label}</text>
              <rect x="390" y={row.y} width={i === 0 ? 210 : 250} height="38" rx="7" fill={row.color} opacity=".82" />
              <rect x={i === 0 ? 615 : 655} y={row.y} width={i === 2 ? 125 : 180} height="38" rx="7" fill={row.color} opacity=".56" />
              <rect x={i === 1 ? 845 : 850} y={row.y} width={i === 0 ? 160 : 135} height="38" rx="7" fill={row.color} opacity=".38" />
            </g>
          ))}
          <line x1={390 + ((frame * 4) % 600)} y1="215" x2={390 + ((frame * 4) % 600)} y2="485" stroke={C.red} strokeWidth="3" />
          {visual === "export" && <g transform="translate(1135 320) scale(.48)"><Watch frame={frame} size={150} /></g>}
        </>
      ) : (
        <>
          <PaperCard x={245} y={186} w={220} h={225} label={visual === "compute" ? "GPU JOB" : "KEYFRAME"} accent={C.red} tilt={-3} />
          <g transform="translate(658 306)">
            <rect x="-142" y="-104" width="284" height="208" rx="12" fill="#E8DDCB" stroke={C.ink} strokeWidth="3" />
            <rect x="-121" y="-83" width="242" height="166" rx="7" fill={C.teal} />
            <circle cx="-38" cy="-26" r="27" fill={C.brass} />
            <path d="M -114 66 L -37 -11 L 17 42 L 54 4 L 113 66 Z" fill={C.surface} />
            <g transform="translate(42 46) scale(.28)"><Watch frame={frame} size={150} /></g>
          </g>
          <path d="M 470 302 H 510 M 800 302 H 851" stroke={C.red} strokeWidth="5" />
          <path d="M 510 302 l -15 -10 v 20 Z M 851 302 l -15 -10 v 20 Z" fill={C.red} />
          <PaperCard x={875} y={176} w={225} h={235} label={visual === "video" ? "MOTION TAKE" : "APPROVED"} accent={C.teal} tilt={3} />
          <Gear x={1140} y={435} r={42} rotation={rotation} />
        </>
      )}
      {!compact && (
        <g transform={`translate(1130 190) scale(.38)`} opacity=".85">
          <Watch frame={frame} size={150} />
        </g>
      )}
      <circle cx="95" cy="105" r="8" fill={C.red} />
      <circle cx="1225" cy="535" r="7" fill={C.brass} />
      <path d="M 80 548 C 140 530 168 560 223 543" fill="none" stroke={C.teal} strokeWidth="3" opacity=".6" />
      <text x="86" y="575" fill={C.muted} fontSize="15" letterSpacing="3" fontFamily="Arial, sans-serif">THE WATCHMAKER PROJECT</text>
    </svg>
  );
};

const ActiveCaption: React.FC<{ lines: GuideLine[] }> = ({ lines }) => {
  const frame = useCurrentFrame();
  const active = lines.find((line) => frame >= line.startFrame && frame < line.startFrame + line.durationFrames);
  if (!active) return null;
  const remaining = active.startFrame + active.durationFrames - frame;
  const opacity = interpolate(remaining, [0, 7], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <div style={{
      position: "absolute",
      left: 255,
      right: 255,
      bottom: 128,
      minHeight: 62,
      padding: "14px 28px",
      borderRadius: 12,
      background: "rgba(251,248,242,.96)",
      border: `1px solid ${C.pale}`,
      boxShadow: "0 4px 16px #1b1a1712",
      color: C.ink,
      textAlign: "center",
      font: "600 28px/1.3 Arial, sans-serif",
      opacity,
    }}>{active.text}</div>
  );
};

const SegmentScene: React.FC<{ segment: GuideSegment }> = ({ segment }) => {
  const frame = useCurrentFrame();
  const enter = interpolate(frame, [0, 20], [0, 1], { extrapolateRight: "clamp", easing: ease });
  const y = interpolate(enter, [0, 1], [22, 0]);
  const count = segment.n ?? (segment.kind === "outro" ? 22 : 0);
  const visual = segment.visual === "intro" || segment.visual === "outro";
  const num = String(segment.n ?? "22").padStart(2, "0");
  return (
    <AbsoluteFill style={{ background: C.paper, color: C.ink, fontFamily: "Arial, sans-serif" }}>
      <AbsoluteFill style={{ opacity: 0.34, backgroundImage: "repeating-linear-gradient(0deg, transparent 0px, transparent 23px, #6b655b0a 24px)" }} />
      <div style={{ position: "absolute", top: 54, left: 140, right: 140, height: 58, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div style={{ color: C.teal, fontSize: 17, fontWeight: 700, letterSpacing: 3 }}>PISTACHIO'S STUDIO · FIELD GUIDE</div>
        <div style={{ color: C.muted, fontSize: 16, fontWeight: 700, letterSpacing: 2 }}>{segment.phase}</div>
      </div>
      <div style={{
        position: "absolute",
        top: 125,
        left: 140,
        right: 140,
        height: 88,
        display: "flex",
        alignItems: "baseline",
        gap: 24,
        opacity: enter,
        transform: `translateY(${y}px)`,
      }}>
        <div style={{ color: segment.kind === "step" ? C.red : C.brass, fontSize: 25, fontWeight: 800, letterSpacing: 2 }}>{visual ? "FILM GUIDE" : `STEP ${num} / 22`}</div>
        <div style={{ color: C.ink, fontSize: 52, fontWeight: 750, letterSpacing: -1 }}>{segment.title}</div>
      </div>
      <div style={{ position: "absolute", top: 220, left: 140, right: 140, height: 465, transform: `translateY(${(1 - enter) * 14}px)`, opacity: enter }}>
        <Art visual={segment.visual} frame={frame} n={count} isIntro={segment.kind === "intro"} />
      </div>
      <div style={{ position: "absolute", left: 140, right: 140, bottom: 316, display: "grid", gridTemplateColumns: "1fr 1fr 1.2fr", gap: 18, opacity: enter }}>
        {[
          { tag: "YOU", text: segment.you, color: C.red },
          { tag: "STUDIO", text: segment.studio, color: C.teal },
          { tag: "NEXT", text: segment.handoff, color: C.brass },
        ].map((item, index) => (
          <div key={item.tag} style={{
            height: 74,
            boxSizing: "border-box",
            padding: "12px 18px",
            background: C.surface,
            border: `1px solid ${C.pale}`,
            borderLeft: `5px solid ${item.color}`,
            borderRadius: 8,
            transform: `translateY(${interpolate(frame, [8 + index * 4, 24 + index * 4], [12, 0], { extrapolateRight: "clamp", easing: ease })}px)`,
            boxShadow: "0 4px 12px #1b1a170a",
          }}>
            <div style={{ color: item.color, fontSize: 13, fontWeight: 800, letterSpacing: 2, marginBottom: 5 }}>{item.tag}</div>
            <div style={{ color: C.ink, fontSize: 19, fontWeight: 650, lineHeight: 1.2 }}>{item.text}</div>
          </div>
        ))}
      </div>
      <div style={{ position: "absolute", left: 140, top: 192, color: C.muted, fontSize: 17, letterSpacing: 0.4, opacity: enter }}>
        <span style={{ color: C.red, fontWeight: 800, letterSpacing: 1 }}>FILMCRAFT</span>
        <span style={{ marginLeft: 12 }}>{segment.craft}</span>
      </div>
      <StepTrack active={segment.n ?? (segment.kind === "outro" ? 22 : 0)} />
      <ActiveCaption lines={segment.lines} />
      {segment.lines.map((line) => (
        <Sequence key={`${segment.id}-${line.audioSrc}`} from={line.startFrame} durationInFrames={line.durationFrames}>
          <Audio src={staticFile(line.audioSrc)} />
        </Sequence>
      ))}
      <div style={{ position: "absolute", right: 140, bottom: 33, color: C.muted, fontSize: 14, letterSpacing: 2 }}>
        {segment.kind === "step" ? `${segment.n?.toString().padStart(2, "0")} / 22` : "PAPER • BRASS • INK"}
      </div>
    </AbsoluteFill>
  );
};

export const StudioFilmGuide: React.FC<StudioFilmGuideProps> = ({ segments }) => (
  <AbsoluteFill>
    {segments.map((segment) => (
      <Sequence key={segment.id} from={segment.startFrame} durationInFrames={segment.durationFrames}>
        <SegmentScene segment={segment} />
      </Sequence>
    ))}
  </AbsoluteFill>
);

export const calculateStudioFilmGuideMetadata: CalculateMetadataFunction<StudioFilmGuideProps> = ({ props }) => ({
  durationInFrames: Math.max(
    1,
    ...props.segments.map((segment) => segment.startFrame + segment.durationFrames),
  ),
});
