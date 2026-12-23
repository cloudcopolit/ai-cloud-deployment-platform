package agent

import (
	"encoding/json"
	"fmt"
	"maps"
	"slices"
	"strconv"
	"strings"

	"github.com/cloudcopolit/ai-cloud-deployment-platform/go/internal/bridge"
)

// The names of everything an environment has here follow from its app name, so it can be found
// and removed completely. Labels say the same to whoever looks with `docker ps`.
const (
	proxyName    = "cloudpilot-proxy"
	proxyNetwork = "cloudpilot"
	labelApp     = "cloudpilot.app"
	labelRelease = "cloudpilot.release"
	labelService = "cloudpilot.service"
)

func releaseProject(app, release string) string { return app + "-" + release }
func dataProject(app string) string             { return app + "-data" }

// host name of a service for the proxy: one per release, so both can run while traffic moves
func upstream(app, release, service string) string {
	return releaseProject(app, release) + "-" + service
}

type object = map[string]any

// literal keeps Compose from reading $NAME in a value as a variable of its own.
func literal(values map[string]string) map[string]string {
	out := make(map[string]string, len(values))
	for name, value := range values {
		out[name] = strings.ReplaceAll(value, "$", "$$")
	}
	return out
}

// harden is what every container gets, whatever the plan says: no new rights inside, no raw
// network access, limits, and logs that do not fill the disk.
func harden(service object, labels map[string]string) object {
	service["security_opt"] = []string{"no-new-privileges:true"}
	service["cap_drop"] = []string{"NET_RAW", "MKNOD", "AUDIT_WRITE", "SYS_CHROOT"}
	service["pids_limit"] = 4096
	service["restart"] = "unless-stopped"
	service["logging"] = object{"driver": "local", "options": object{"max-size": "20m", "max-file": "5"}}
	service["labels"] = labels
	return service
}

// releaseFile is the Compose file of one release: the services and workers of this server. JSON is
// valid YAML. It holds the values of secrets, so it is written for root only.
func releaseFile(p *Plan, here []Service, environment map[string]string) ([]byte, error) {
	services := object{}
	for _, s := range here {
		values := maps.Clone(environment)
		networks := object{"app": object{"aliases": []string{s.Name}}}
		if s.Port != 0 {
			values["PORT"] = strconv.Itoa(s.Port)
			networks["proxy"] = object{"aliases": []string{upstream(p.App, p.Release, s.Name)}}
		}
		service := object{
			"image":       s.Image,
			"pull_policy": "never", // it was built here
			"init":        true,
			"environment": literal(values),
			"networks":    networks,
			"cpus":        s.CPUs,
			"mem_limit":   fmt.Sprintf("%dm", s.MemoryMB),
			"deploy":      object{"replicas": s.Copies},
		}
		if len(s.Command) > 0 {
			command := make([]string, len(s.Command))
			for i, word := range s.Command {
				command[i] = strings.ReplaceAll(word, "$", "$$")
			}
			service["command"] = command
		}
		labels := map[string]string{labelApp: p.App, labelRelease: p.Release, labelService: s.Name}
		services[s.Name] = harden(service, labels)
	}
	return json.MarshalIndent(object{
		"name":     releaseProject(p.App, p.Release),
		"services": services,
		"networks": object{
			"app":   object{"external": true, "name": p.App},
			"proxy": object{"external": true, "name": proxyNetwork},
		},
	}, "", "  ")
}

// bridgeFile is the Compose file of the program between the servers of an environment. It is this
// agent's own program, in a container that can reach the environment's network and the proxy, and
// sees one folder. On the main server the others find it on one port.
func bridgeFile(p *Plan, own program, folder string, c bridge.Config) ([]byte, error) {
	networks := object{"app": object{}}
	service := object{
		"image":      p.ProxyImage, // any image will do; this one is here already
		"entrypoint": []string{"/cloudpilot-agent"},
		"command":    []string{"bridge"},
		"user":       "0:0",
		"read_only":  true,
		"networks":   networks,
		"mem_limit":  "256m",
		"volumes":    []string{own.path + ":/cloudpilot-agent:ro,z", folder + ":/bridge:z"},
	}
	if c.Main == nil {
		networks["proxy"] = object{"aliases": []string{bridgeName(p.App)}}
		service["ports"] = []string{fmt.Sprintf("%d:%d", p.Fleet.Port, bridge.Port)}
	} else {
		// here the copies find the data stores under the names they have on the main server
		networks["app"] = object{"aliases": slices.Sorted(maps.Keys(c.Listen))}
		networks["proxy"] = object{}
	}
	// a new agent brings a new bridge with the next deployment
	labels := map[string]string{labelApp: p.App, labelService: "bridge", "cloudpilot.program": own.sum}
	return json.MarshalIndent(object{
		"name":     bridgeName(p.App),
		"services": object{"bridge": harden(service, labels)},
		"networks": object{
			"app":   object{"external": true, "name": p.App},
			"proxy": object{"external": true, "name": proxyNetwork},
		},
	}, "", "  ")
}

// program is the file of this agent on the server.
type program struct{ path, sum string }

// ───────────────────────── data ─────────────────────────

// engine is what the agent knows about one kind of database.
type engine struct {
	scheme string
	port   int
	folder string // where the image keeps its files
	// ready and the backups run inside the container, where the password already is
	ready   []string
	dump    []string
	restore []string
	suffix  string
}

const databaseUser, databaseName = "app", "app"

var engines = map[string]engine{
	"postgres": {
		scheme:  "postgresql",
		port:    5432,
		folder:  "/var/lib/postgresql/data",
		ready:   []string{"pg_isready", "-h", "127.0.0.1", "-U", databaseUser, "-d", databaseName},
		dump:    []string{"pg_dump", "-U", databaseUser, "-d", databaseName, "--format=custom"},
		restore: []string{"pg_restore", "-U", databaseUser, "-d", databaseName, "--clean", "--if-exists", "--no-owner", "--exit-on-error", "--single-transaction"},
		suffix:  ".dump",
	},
	"mysql": {
		scheme:  "mysql",
		port:    3306,
		folder:  "/var/lib/mysql",
		ready:   []string{"sh", "-c", `MYSQL_PWD="$MYSQL_PASSWORD" mysqladmin ping -h 127.0.0.1 -u "$MYSQL_USER" --silent`},
		dump:    []string{"sh", "-c", `MYSQL_PWD="$MYSQL_PASSWORD" exec mysqldump --single-transaction --routines --no-tablespaces -h 127.0.0.1 -u "$MYSQL_USER" "$MYSQL_DATABASE"`},
		restore: []string{"sh", "-c", `MYSQL_PWD="$MYSQL_PASSWORD" exec mysql -h 127.0.0.1 -u "$MYSQL_USER" "$MYSQL_DATABASE"`},
		suffix:  ".sql",
	},
}

// Credentials are made on this server, for its own databases, and stay here.
type Credentials struct {
	Database string `json:"database"`
	Root     string `json:"root"`
}

func databaseVolume(app string) string { return app + "-database" }

// dataFile is the Compose file of what outlives releases: the database and the cache.
func dataFile(p *Plan, secret Credentials) ([]byte, error) {
	services, volumes := object{}, object{}
	labels := func(name string) map[string]string {
		return map[string]string{labelApp: p.App, labelService: name}
	}
	alias := func(name string) object { return object{"app": object{"aliases": []string{name}}} }
	if d := p.Database; d != nil {
		values := map[string]string{
			"POSTGRES_USER": databaseUser, "POSTGRES_DB": databaseName, "POSTGRES_PASSWORD": secret.Database,
		}
		if d.Engine == "mysql" {
			values = map[string]string{
				"MYSQL_USER": databaseUser, "MYSQL_DATABASE": databaseName,
				"MYSQL_PASSWORD": secret.Database, "MYSQL_ROOT_PASSWORD": secret.Root,
			}
		}
		services["database"] = harden(object{
			"image":       d.Image,
			"environment": literal(values),
			"networks":    alias("database"),
			"shm_size":    "256m",
			// a database writes everything down before it stops; that can take a moment
			"stop_grace_period": "90s",
			"volumes":           []string{"files:" + engines[d.Engine].folder},
		}, labels("database"))
		volumes["files"] = object{"name": databaseVolume(p.App), "labels": map[string]string{labelApp: p.App}}
	}
	if c := p.Cache; c != nil {
		services["cache"] = harden(object{
			"image": c.Image,
			// only this environment's own network reaches it, so it needs no password
			"command":   []string{"valkey-server", "--protected-mode", "no", "--save", "", "--appendonly", "no", "--maxmemory", "96mb", "--maxmemory-policy", "volatile-lru"},
			"networks":  alias("cache"),
			"mem_limit": "160m",
		}, labels("cache"))
	}
	return json.MarshalIndent(object{
		"name":     dataProject(p.App),
		"services": services,
		"volumes":  volumes,
		"networks": object{"app": object{"external": true, "name": p.App}},
	}, "", "  ")
}

// environmentOf is what the application learns: the address, the data stores, and then the
// customer's own values, which win.
func environmentOf(p *Plan, secret Credentials, secrets map[string]string) map[string]string {
	values := map[string]string{"APP_URL": p.Site.URL}
	if d := p.Database; d != nil {
		kind := engines[d.Engine]
		port := strconv.Itoa(kind.port)
		maps.Copy(values, map[string]string{
			"DATABASE_URL": fmt.Sprintf("%s://%s:%s@database:%s/%s", kind.scheme, databaseUser, secret.Database, port, databaseName),
			"DB_HOST":      "database", "DB_PORT": port, "DB_NAME": databaseName,
			"DB_USER": databaseUser, "DB_PASSWORD": secret.Database,
		})
	}
	if p.Cache != nil {
		maps.Copy(values, map[string]string{
			"REDIS_URL": "redis://cache:6379/0", "REDIS_HOST": "cache", "REDIS_PORT": "6379",
		})
	}
	maps.Copy(values, p.Environment)
	maps.Copy(values, secrets)
	return values
}
