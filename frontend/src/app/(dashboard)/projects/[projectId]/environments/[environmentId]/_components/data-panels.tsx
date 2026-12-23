import { Panel } from '@/components/deployments/panel'
import { Select } from '@/components/ui/select'
import type { EnvironmentSettings } from '@/lib/api/schemas'
import { CACHE_NODES, DATABASE_CLASSES } from '@/lib/deployments/sizes'
import { Field, NumberField, Option } from '@/components/app/field'

type Props<Part extends 'database' | 'cache'> = {
  value: EnvironmentSettings[Part]
  disabled: boolean
  onChange: (change: Partial<EnvironmentSettings[Part]>) => void
}

export function DatabasePanel({ value, disabled, onChange }: Props<'database'>) {
  return (
    <Panel title="Database">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Size">
          {(control) => (
            <Select
              {...control}
              value={value.instance_class}
              disabled={disabled}
              onChange={(event) => onChange({ instance_class: event.target.value })}
            >
              {DATABASE_CLASSES.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <NumberField
          label="Backups kept for (days)"
          hint="0 turns backups off."
          value={value.backup_days}
          min={0}
          max={35}
          disabled={disabled}
          onChange={(backup_days) => onChange({ backup_days })}
        />
        <NumberField
          label="Storage (GB)"
          hint="Storage can grow later, never shrink."
          value={value.storage_gb}
          min={20}
          max={1000}
          disabled={disabled}
          onChange={(storage_gb) => onChange({ storage_gb })}
        />
        <NumberField
          label="Grow by itself up to (GB)"
          value={value.max_storage_gb}
          min={20}
          max={4000}
          disabled={disabled}
          onChange={(max_storage_gb) => onChange({ max_storage_gb })}
        />
      </div>
      <div className="space-y-3 pt-1">
        <Option
          title="Standby copy in another data center"
          text="Takes over by itself when the first one fails. Doubles the price of the database."
          checked={value.multi_az}
          disabled={disabled}
          onChange={(multi_az) => onChange({ multi_az })}
        />
        <Option
          title="Final snapshot"
          text="Keeps a last copy of the data when the environment is destroyed."
          checked={value.final_snapshot}
          disabled={disabled}
          onChange={(final_snapshot) => onChange({ final_snapshot })}
        />
        <Option
          title="Encrypted connections only"
          text="Refuses connections without TLS. The application has to use TLS for its database."
          checked={value.require_tls}
          disabled={disabled}
          onChange={(require_tls) => onChange({ require_tls })}
        />
      </div>
    </Panel>
  )
}

/** On a server the database is a container next to the application: only its backups are a choice. */
export function ServerDatabasePanel({ value, disabled, onChange }: Props<'database'>) {
  return (
    <Panel
      title="Database"
      description="It runs next to the application and nothing outside the environment reaches it. Its files and its backups stay on your server: copy the backups somewhere else as well."
    >
      <NumberField
        label="Daily backups kept for (days)"
        hint="0 turns them off. A backup before every release is always made."
        value={value.backup_days}
        min={0}
        max={35}
        disabled={disabled}
        onChange={(backup_days) => onChange({ backup_days })}
      />
      <Option
        title="Last backup"
        text="Saves the data once more when the environment is destroyed."
        checked={value.final_snapshot}
        disabled={disabled}
        onChange={(final_snapshot) => onChange({ final_snapshot })}
      />
    </Panel>
  )
}

export function CachePanel({ value, disabled, onChange }: Props<'cache'>) {
  return (
    <Panel title="Cache" description="Valkey, which answers like Redis. The application finds it in REDIS_URL.">
      <Field label="Memory">
        {(control) => (
          <Select
            {...control}
            value={value.node_type}
            disabled={disabled}
            onChange={(event) => onChange({ node_type: event.target.value })}
          >
            {CACHE_NODES.map((node) => (
              <option key={node.id} value={node.id}>
                {node.label}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Option
        title="Standby copy in another data center"
        text="Takes over by itself when the first one fails. Doubles the price of the cache."
        checked={value.standby}
        disabled={disabled}
        onChange={(standby) => onChange({ standby })}
      />
    </Panel>
  )
}
