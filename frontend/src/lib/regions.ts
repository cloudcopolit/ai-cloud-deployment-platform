/** Regions CloudPilot has prices for, so it can keep a deployment inside its budget. */
export const REGIONS = [
  { id: 'us-east-1', label: 'US East (N. Virginia)' },
  { id: 'eu-west-1', label: 'Europe (Ireland)' },
  { id: 'eu-central-1', label: 'Europe (Frankfurt)' },
  { id: 'me-central-1', label: 'Middle East (UAE)' },
  { id: 'ap-southeast-1', label: 'Asia Pacific (Singapore)' }
] as const
