import { Panel } from '@/components/deployments/panel'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import type { ServiceEstimate, ServiceSize } from '@/lib/api/schemas'
import { FARGATE, memoryFor, sizeText } from '@/lib/deployments/sizes'
import { Field, NumberField, Option } from '@/components/app/field'

function SizeFields({
  size,
  fixed,
  disabled,
  onChange
}: {
  size: ServiceSize
  /** no copies start by themselves */
  fixed: boolean
  disabled: boolean
  onChange: (change: Partial<ServiceSize>) => void
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label="Processor of one copy">
        {(control) => (
          <Select
            {...control}
            value={size.cpu}
            disabled={disabled}
            onChange={(event) => {
              const cpu = Number(event.target.value)
              onChange({ cpu, memory: memoryFor(cpu, size.memory) })
            }}
          >
            {Object.keys(FARGATE).map((cpu) => (
              <option key={cpu} value={cpu}>
                {Number(cpu) / 1024} vCPU
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label="Memory of one copy">
        {(control) => (
          <Select
            {...control}
            value={size.memory}
            disabled={disabled}
            onChange={(event) => onChange({ memory: Number(event.target.value) })}
          >
            {(FARGATE[size.cpu] ?? [size.memory]).map((memory) => (
              <option key={memory} value={memory}>
                {memory / 1024} GB
              </option>
            ))}
          </Select>
        )}
      </Field>
      <NumberField
        label="Copies that always run"
        hint="Two or more keep the application up while one is replaced."
        value={size.min_tasks}
        min={1}
        max={20}
        disabled={disabled}
        onChange={(min_tasks) => onChange({ min_tasks, max_tasks: Math.max(min_tasks || 1, size.max_tasks) })}
      />
      {fixed ? null : (
        <NumberField
          label="Most copies under load"
          value={size.max_tasks}
          min={size.min_tasks || 1}
          max={50}
          disabled={disabled}
          onChange={(max_tasks) => onChange({ max_tasks })}
        />
      )}
    </div>
  )
}

function without(own: Record<string, ServiceSize>, name: string): Record<string, ServiceSize> {
  return Object.fromEntries(Object.entries(own).filter(([other]) => other !== name))
}

/** The size every service gets, and the services that need another one. */
export function ServicesPanel({
  size,
  services,
  own,
  fixed,
  onServer,
  grows,
  onGrows,
  disabled,
  onSize,
  onOwn
}: {
  size: ServiceSize
  services: ServiceEstimate[]
  own: Record<string, ServiceSize>
  fixed: boolean
  onServer: boolean
  grows: boolean
  onGrows: (grows: boolean) => void
  disabled: boolean
  onSize: (change: Partial<ServiceSize>) => void
  onOwn: (own: Record<string, ServiceSize>) => void
}) {
  const several = services.length > 1
  return (
    <Panel
      title="Application"
      description={
        onServer
          ? 'Each copy gets at most this much of your server.'
          : 'Each copy has its own processor and memory. More copies start by themselves under load and stop when it is over.'
      }
    >
      {onServer ? (
        <Option
          title="Start more copies when they are busy"
          text="When the copies use most of their processor for two minutes, another one starts, up to the most you allow and only while the server has memory for it. After ten quiet minutes they stop again, one by one."
          checked={grows}
          disabled={disabled}
          onChange={onGrows}
        />
      ) : null}
      <SizeFields size={size} fixed={fixed} disabled={disabled} onChange={onSize} />
      {several ? (
        <div className="space-y-2 pt-2">
          <h3 className="text-sm font-medium">Services of this project</h3>
          <p className="text-xs text-muted-foreground">
            They use the size above until you give one its own. A worker runs as one copy, because two copies of a scheduler would
            do everything twice.
          </p>
          <ul className="divide-y rounded-xl border">
            {services.map((service) => {
              const chosen = own[service.name]
              return (
                <li key={service.name} className="space-y-3 p-3">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono text-sm">{service.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {service.worker ? 'Worker · ' : ''}
                        {sizeText(chosen ?? service.size)}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={disabled}
                      aria-label={`${chosen ? 'Use the shared size for' : 'Own size for'} ${service.name}`}
                      onClick={() => onOwn(chosen ? without(own, service.name) : { ...own, [service.name]: service.size })}
                    >
                      {chosen ? 'Use the shared size' : 'Own size'}
                    </Button>
                  </div>
                  {chosen ? (
                    <fieldset>
                      <legend className="sr-only">Size of {service.name}</legend>
                      <SizeFields
                        size={chosen}
                        fixed={fixed}
                        disabled={disabled}
                        onChange={(change) => onOwn({ ...own, [service.name]: { ...chosen, ...change } })}
                      />
                    </fieldset>
                  ) : null}
                </li>
              )
            })}
          </ul>
        </div>
      ) : null}
    </Panel>
  )
}
