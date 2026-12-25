const DRAWING = { viewBox: '-750 -750 1500 1500', fill: 'none', className: 'absolute inset-0 size-full' } as const

/** Behind the headline. It leans a little towards the pointer, and answers when the example is live
 *  (`has-` on the ring: the board is a part of the same section). Decoration, so it stops completely for
 *  whoever wants less motion. */
export function Radar() {
  return (
    <div aria-hidden data-motion="radar" className="pointer-events-none absolute -end-[38.75rem] -top-40 size-[93.75rem]">
      <svg {...DRAWING} className={`${DRAWING.className} stroke-[#242424]`}>
        <circle r="330" />
        <circle r="500" />
        <circle r="700" />
        <path d="M-740 0H740M0-740V740M-523-523 523 523M-523 523 523-523" />
      </svg>
      <svg {...DRAWING} className={`${DRAWING.className} animate-[spin_160s_linear_infinite] stroke-[#4a4a4a]`}>
        <circle r="512" strokeWidth="16" strokeDasharray="1.5 16.37" />
      </svg>
      <div className="radar-sweep absolute inset-0 animate-[spin_11s_linear_infinite] opacity-75">
        <span className="absolute inset-[15.625rem] rounded-full bg-[radial-gradient(circle,rgba(47,107,255,.05)_30%,rgba(25,211,197,.2)_70%)]" />
        <svg {...DRAWING} className={`${DRAWING.className} stroke-brand-teal`}>
          <circle r="500" strokeWidth="2" />
          <circle r="330" className="stroke-brand-blue" strokeWidth="1.5" />
          <circle r="512" strokeWidth="18" strokeDasharray="2.4 15.47" />
        </svg>
      </div>
      <span className="absolute inset-[14.875rem] rounded-full border-3 border-brand-teal opacity-0 motion-safe:group-has-data-[moment=live]/hero:animate-[radar-answers_1.6s_ease-out_2]" />
    </div>
  )
}
