export function LeoIcon({ size }: { size: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="64 80 896 896"
      fill="currentColor"
      className="shrink-0 text-[var(--primary)] dark:text-[#d5ff30]"
    >
      <path
        fillRule="evenodd"
        d="M117 185 Q118 166 135 159 Q150 152 165 163 C220 206 281 235 333 218
          Q512 151 691 218 C743 235 804 206 859 163 Q874 152 889 159 Q906 166 907 185
          Q912 252 871 314 Q858 337 873 359 Q941 457 940 567
          C940 774 765 900 512 900 C259 900 84 774 84 567 Q83 457 151 359
          Q166 337 153 314 Q112 252 117 185 Z
          M161 555 C161 437 236 360 330 360 Q430 360 489 450 C500 466 524 466 535 450
          Q594 360 694 360 C788 360 863 437 863 555 C863 716 717 815 512 815
          C307 815 161 716 161 555 Z"
      />
      <circle cx="344" cy="545" r="77" />
      <circle cx="680" cy="545" r="77" />
      <path d="M460 640 C460 578 564 578 564 640 C564 663 533 718 512 718 C491 718 460 663 460 640Z" />
    </svg>
  );
}
