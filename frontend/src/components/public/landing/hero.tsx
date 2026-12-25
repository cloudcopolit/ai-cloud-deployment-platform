import { GitHubMark } from '@/components/brand/logo'
import { Magnet, Title } from '@/components/motion/parts'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useText } from '#text'
import { LiveExample } from './live-example'
import { Radar } from './radar'

const LARGE = 'h-12 px-5 text-base'

export function Hero() {
  const t = useText()
  return (
    <section aria-labelledby="top" className="group/hero relative overflow-clip pt-14 pb-20 sm:pt-20 sm:pb-24">
      <Radar />
      <div className="relative mx-auto max-w-6xl px-4 sm:px-6">
        <Title
          as="h1"
          id="top"
          className="max-w-5xl text-5xl leading-[0.96] tracking-tight sm:text-7xl lg:text-8xl rtl:leading-[1.3] rtl:tracking-normal rtl:sm:text-6xl rtl:lg:text-7xl"
        >
          {t('Know what changes in your cloud before it changes')}
        </Title>
        <div className="mt-8 mb-12 flex flex-wrap items-end justify-between gap-x-12 gap-y-6 sm:mb-14">
          <p className="max-w-xl text-lg text-muted-foreground sm:text-xl">
            {t(
              'CloudPilot reads your repository and writes a plan with every change and the monthly price. You approve it, and your app runs in your own AWS account or on your own server.'
            )}
          </p>
          <div className="flex flex-wrap gap-3">
            <Magnet href={t.to('/login')} className={cn(buttonVariants({ size: 'lg' }), LARGE)}>
              <GitHubMark className="size-5" />
              {t('Start with GitHub')}
            </Magnet>
            <Magnet
              href="#how-it-works"
              className={cn(buttonVariants({ size: 'lg', variant: 'outline' }), LARGE, 'bg-background')}
            >
              {t('See how it works')}
            </Magnet>
          </div>
        </div>
        {/* the board lies down a little until it is read */}
        <div data-motion="lean" className="origin-top">
          <LiveExample button={cn(buttonVariants({ size: 'lg' }), LARGE, 'mt-4 max-sm:w-full')} />
        </div>
        <p className="mt-4 text-sm text-muted-foreground">
          {t('Price and times from a real run of this public repository on AWS, 24 December 2026.')}
        </p>
      </div>
    </section>
  )
}
