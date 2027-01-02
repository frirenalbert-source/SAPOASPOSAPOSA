import React from "react";
import {
  siDiscord,
  siSpotify,
  siSteam,
  siPlaystation,
  siApple,
  siNetflix,
  siRoblox,
  siTelegram,
} from "simple-icons";
import { Sparkle, Gamepad2 } from "lucide-react";
export const styles = {
  premium: ["#4822d3", "#bc6efa", null, "Premium"],
  roblox: ["#181b23", "#77819a", siRoblox, "Roblox"],
  steam: ["#062056", "#168bdb", siSteam, "Steam"],
  stars: ["#0054d6", "#28ceff", null, "Stars"],
  discord: ["#332cbb", "#869bff", siDiscord, "Discord"],
  spotify: ["#02552d", "#1bdb7e", siSpotify, "Spotify"],
  xbox: ["#07572c", "#48b553", null, "Xbox"],
  ps: ["#0032bd", "#3987ff", siPlaystation, "PlayStation"],
  netflix: ["#580013", "#f72a32", siNetflix, "Netflix"],
  apple: ["#39234e", "#e489b9", siApple, "Apple"],
  telegram: ["#0350bd", "#26bef5", siTelegram, "Telegram"],
};
export function Star({ size = 20 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      aria-label="звёзд"
      className="gold"
    >
      <path
        fill="#ffb211"
        stroke="#ffb211"
        strokeLinejoin="round"
        strokeWidth="10"
        d="M50 9L63 36 94 40 71 61 77 91 50 76 23 91 29 61 6 40 37 36Z"
      />
      <path
        fill="#ffda54"
        d="M50 6L63 36 93 40 71 61 50 50 23 90 29 61 6 40 37 36Z"
      />
      <path fill="#fff3ac" d="M50 6L46 42 8 40 36 35Z" />
    </svg>
  );
}
function Gem({ gold }) {
  return (
    <svg viewBox="0 0 120 120" className="gem">
      <defs>
        <linearGradient id={gold ? "sun" : "ice"} x2=".35" y2="1">
          {(gold
            ? ["#fff693", "#ffcf16", "#ff9d02"]
            : ["white", "#f6f1ff", "#ad94ff"]
          ).map((x, i) => (
            <stop key={i} offset={i * 0.5} stopColor={x} />
          ))}
        </linearGradient>
      </defs>
      <path
        d="M54 12 Q60 0 66 12L79 39 108 43 Q121 45 111 55L90 76 95 104 Q97 116 86 110L60 96 34 110 Q23 116 25 104L30 76 9 55Q-1 45 12 43L41 39Z"
        fill={"url(#" + (gold ? "sun" : "ice") + ")"}
        stroke={gold ? "#ffec80" : "#fff"}
        strokeWidth="2"
      />
      <path
        d="M60 11L60 63 14 48 44 43Z M60 63L87 77 91 106Z"
        fill="white"
        opacity=".58"
      />
      <path
        d="M60 63L76 43 108 47Z M60 63L34 76 29 106Z"
        fill="white"
        opacity=".32"
      />
      <path
        d="M60 63L60 93 30 107Z M61 63L77 43 60 11Z"
        fill={gold ? "#ed8300" : "#896eff"}
        opacity=".24"
      />
    </svg>
  );
}
export function Art({ kind }) {
  const [a, b, icon] = styles[kind] || styles.telegram;
  return (
    <div className={"art " + kind} style={{ "--a": a, "--b": b }}>
      <span className="orbit" />
      <span className="orbit two" />
      {[
        [21, 30, 12],
        [71, 74, 16],
        [33, 80, 7],
        [66, 21, 8],
        [15, 66, 6],
        [82, 45, 6],
      ].map(([x, y, d]) => (
        <Sparkle
          key={x}
          size={d}
          style={{ left: x + "%", top: y + "%" }}
          fill="currentColor"
        />
      ))}
      {kind === "xbox" ? <Gamepad2 className="brand" /> : icon ? (
        <svg viewBox="0 0 24 24" className="brand">
          <path fill="currentColor" d={icon.path} />
        </svg>
      ) : (
        <Gem gold={kind === "stars"} />
      )}
    </div>
  );
}
