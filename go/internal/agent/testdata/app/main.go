// The application the agent's tests deploy: it says which version it is, what it was given and
// whether it reaches its database and its cache.
package main

import (
	"bufio"
	"fmt"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"
)

func main() {
	if os.Getenv("CRASH") != "" {
		log.Println("it crashed on purpose")
		os.Exit(3)
	}
	if len(os.Args) > 1 && os.Args[1] == "work" {
		for { // a worker
			time.Sleep(time.Hour)
		}
	}
	say := func(path string, answer func(*http.Request) string) {
		http.HandleFunc(path, func(w http.ResponseWriter, r *http.Request) { fmt.Fprintln(w, answer(r)) })
	}
	say("/health", func(*http.Request) string { return "ok" })
	say("/who", func(*http.Request) string {
		time.Sleep(50 * time.Millisecond) // so that visitors who come together are here together
		name, _ := os.Hostname()
		return name
	})
	say("/version", func(*http.Request) string { return os.Getenv("VERSION") })
	say("/env/{name}", func(r *http.Request) string { return os.Getenv(r.PathValue("name")) })
	say("/path/", func(r *http.Request) string { return r.URL.Path })
	say("/old/path/", func(r *http.Request) string { return r.URL.Path })
	say("/say/{text}", func(r *http.Request) string {
		fmt.Println("out", r.PathValue("text"))
		fmt.Fprintln(os.Stderr, "err", r.PathValue("text"))
		return "said"
	})
	http.HandleFunc("/fail", func(w http.ResponseWriter, _ *http.Request) { http.Error(w, "broken", 500) })
	say("/cache", func(*http.Request) string { return ask(hostOf("REDIS_URL"), "PING\r\n") })
	say("/database", func(*http.Request) string {
		c, err := net.DialTimeout("tcp", hostOf("DATABASE_URL"), 3*time.Second)
		if err != nil {
			return err.Error()
		}
		c.Close()
		return "reachable"
	})
	log.Fatal(http.ListenAndServe(":"+os.Getenv("PORT"), nil))
}

func hostOf(name string) string {
	u, err := url.Parse(os.Getenv(name))
	if err != nil {
		return ""
	}
	return u.Host
}

func ask(address, question string) string {
	c, err := net.DialTimeout("tcp", address, 3*time.Second)
	if err != nil {
		return err.Error()
	}
	defer c.Close()
	fmt.Fprint(c, question)
	line, _ := bufio.NewReader(c).ReadString('\n')
	return strings.TrimPrefix(strings.TrimSpace(line), "+")
}
