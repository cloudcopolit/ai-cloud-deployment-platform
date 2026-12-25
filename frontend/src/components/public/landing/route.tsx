import { Title } from '@/components/motion/parts'
import { useText } from '#text'
import { Arrow } from './read-so-far'
import { Stops } from './stops'

/** The way from code to a running application, with a line that grows beside it. */
export function Route() {
  const t = useText()
  return (
    <section aria-labelledby="how-it-works" className="border-t py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        <Title
          id="how-it-works"
          className="max-w-2xl scroll-mt-24 text-4xl leading-none sm:text-6xl rtl:leading-snug rtl:sm:text-5xl"
        >
          {t('One route from code to running app')}
        </Title>
        <div className="relative mt-10 grid gap-x-16 grid-cols-[minmax(0,1fr)] ps-9 sm:ps-16 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
          <div aria-hidden data-motion="way" className="absolute inset-y-0 start-2.5 w-0.5 bg-border">
            <div className="absolute inset-0 origin-top [transform:scaleY(0)] bg-linear-to-b from-brand-blue to-brand-teal" />
            <div className="absolute inset-0 motion-reduce:hidden">
              <Arrow down className="absolute -top-4 -left-3.5 size-7.5" />
            </div>
          </div>
          <Stops />
        </div>
      </div>
    </section>
  )
}
