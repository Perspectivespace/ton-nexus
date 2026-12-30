/** Бархатная шапочка на знаке N в шапке. Не сдвигает шапку, касания не ловит. */
export function FestiveHat() {
  return (
    <svg className="fest-hat" viewBox="0 0 40 32" width="26" height="21" aria-hidden>
      <defs>
        <linearGradient id="festHatVelvet" x1="0.1" y1="0" x2="0.9" y2="1">
          <stop offset="0" stopColor="#9A2C3C" />
          <stop offset=".38" stopColor="#6E1A28" />
          <stop offset="1" stopColor="#3A0C14" />
        </linearGradient>
        <linearGradient id="festHatShade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity=".28" />
          <stop offset=".35" stopColor="#fff" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity=".32" />
        </linearGradient>
        <radialGradient id="festHatFur" cx=".3" cy=".25" r=".85">
          <stop offset="0" stopColor="#FFFFFF" />
          <stop offset=".5" stopColor="#F4F1EA" />
          <stop offset="1" stopColor="#C4BEB2" />
        </radialGradient>
        <radialGradient id="festHatPom" cx=".3" cy=".28" r=".78">
          <stop offset="0" stopColor="#FFFFFF" />
          <stop offset=".55" stopColor="#F3EFE7" />
          <stop offset="1" stopColor="#B0AAA0" />
        </radialGradient>
      </defs>
      <ellipse cx="17.5" cy="28.6" rx="12.4" ry="2.2" fill="#000" opacity=".3" />
      <path
        d="M6.4 18.2C7.2 9.2 13.6 3.2 23.4 3.8c5.2.4 9.2 3.8 10.2 8.4.5 2.2-.2 3.8-1.8 4.5L11.6 21.8c-3 .7-5.2-.8-5.2-3.6Z"
        fill="url(#festHatVelvet)"
      />
      <path
        d="M6.4 18.2C7.2 9.2 13.6 3.2 23.4 3.8c5.2.4 9.2 3.8 10.2 8.4.5 2.2-.2 3.8-1.8 4.5L11.6 21.8c-3 .7-5.2-.8-5.2-3.6Z"
        fill="url(#festHatShade)"
      />
      <path
        d="M5.2 19.1c1.6 3.8 7.2 5.8 14.4 5.1 6.4-.6 11.6-2.9 12.8-5.8.4-.9-.3-1.8-1.4-1.6-4 .7-9.2 1.8-13.8 2-4.8.2-9.2-.5-11.1-1.4-.9-.4-1.4.5-.9 1.7Z"
        fill="url(#festHatFur)"
      />
      <ellipse cx="9.4" cy="20.6" rx="2.4" ry="1.7" fill="#fff" opacity=".62" />
      <ellipse cx="16.2" cy="22.6" rx="2.8" ry="1.8" fill="#fff" opacity=".42" />
      <ellipse cx="24.2" cy="21.4" rx="2.5" ry="1.7" fill="#F7F4EE" opacity=".55" />
      <circle cx="32.4" cy="6.6" r="4.1" fill="url(#festHatPom)" />
      <circle cx="31.2" cy="5.4" r="1.3" fill="#fff" opacity=".75" />
    </svg>
  );
}
