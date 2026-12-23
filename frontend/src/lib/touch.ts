/** Worked with a finger: a phone or a tablet, not a laptop's trackpad. */
export const onTouchScreen = (): boolean =>
  window.matchMedia('(pointer: coarse)').matches

/** Narrow enough for the phone layout (App.css switches at the same width). */
export const onPhoneScreen = (): boolean =>
  window.matchMedia('(max-width: 767px)').matches
