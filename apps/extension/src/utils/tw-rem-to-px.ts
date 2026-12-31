import plugin from 'tailwindcss/plugin';

// Convert rem values to px inside Shadow DOM so host page root font-size cannot distort overlays.
const REM_REGEX = /(-?\d*\.?\d+)rem/g;

export default plugin(({ addBase }) => {
  addBase({
    ':host': {
      'font-size': '16px',
      'line-height': '1.5',
    },
  });
});

export function remToPx(value: string, rootPx = 16): string {
  return value.replace(REM_REGEX, (_, n) => `${parseFloat(n) * rootPx}px`);
}
