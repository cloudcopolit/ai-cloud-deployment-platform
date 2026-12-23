package agent

// Facts is what CloudPilot learns about this server: its system, its size, Docker, and which
// ports are taken by which program. No file contents, no values, no names of users.
type Facts struct {
	Hostname    string     `json:"hostname"`
	OS          string     `json:"os"`
	OSVersion   string     `json:"os_version"`
	OSName      string     `json:"os_name"`
	Arch        string     `json:"arch"`
	CPUs        int        `json:"cpus"`
	MemoryMB    int        `json:"memory_mb"`
	DiskTotalGB float64    `json:"disk_total_gb"`
	DiskFreeGB  float64    `json:"disk_free_gb"`
	Docker      string     `json:"docker"`
	Compose     string     `json:"compose"`
	Listeners   []Listener `json:"listeners"`
	Can         []string   `json:"can"` // what this agent knows beyond the first plans
}

type Listener struct {
	Port    int    `json:"port"`
	Process string `json:"process"`
}

func limit(text string, most int) string { return text[:min(len(text), most)] }
