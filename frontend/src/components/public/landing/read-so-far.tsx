/** The arrow of the logo, pointing to where the text goes. */
export function Arrow({ className, down = false }: { className: string; down?: boolean }) {
  return (
    <svg aria-hidden viewBox="-20 -20 40 40" className={`fill-foreground ${down ? '' : 'rtl:-scale-x-100'} ${className}`}>
      <path
        transform={down ? 'rotate(90)' : undefined}
        d="M16 0-13 14-6 0-13-14Z"
        className="stroke-background"
        strokeWidth="5"
        paintOrder="stroke"
      />
    </svg>
  )
}

/** The line under the header: how far the reader is. Out of sight until something moves it. */
export function ReadSoFar() {
  return (
    <div aria-hidden className="absolute inset-x-0 -bottom-px h-0.5 overflow-x-clip motion-reduce:hidden">
      <div
        data-motion="read"
        className="absolute inset-0 [transform:translateX(-100%)] bg-linear-to-r from-brand-blue to-brand-teal rtl:[transform:translateX(100%)] rtl:bg-linear-to-l"
      >
        <Arrow className="absolute -end-2.5 -top-2.5 size-5.5" />
      </div>
    </div>
  )
}
