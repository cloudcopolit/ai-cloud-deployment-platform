package api

import (
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"
)

type outline struct {
	Routes  []string                   `json:"routes"`
	Schemas map[string]map[string]bool `json:"schemas"`
}

func readOutline(t *testing.T) outline {
	t.Helper()
	raw, err := os.ReadFile("testdata/outline.json") // written by scripts/dev/api-types.sh
	if err != nil {
		t.Fatal(err)
	}
	var o outline
	if err := json.Unmarshal(raw, &o); err != nil {
		t.Fatal(err)
	}
	return o
}

// Every field this program reads or sends exists in the API, and what can be null is a pointer.
func TestTypesMatchTheAPI(t *testing.T) {
	schemas := readOutline(t).Schemas
	for schema, value := range map[string]any{
		"UserRead":              User{},
		"ProjectRead":           Project{},
		"EnvironmentRead":       Environment{},
		"DeliveryRead":          Delivery{},
		"PipelineSignedIn":      PipelineSignedIn{},
		"DeliveryCheck":         Check{},
		"DeploymentRead":        Deployment{},
		"DeploymentStepRead":    Step{},
		"DeploymentEnvironment": Deployment{}.Environment,
		"VariablesRead":         Variables{},
		"VariableRead":          Variable{},
		"VariableWrite":         NewVariable{},
		"LogsRequest":           LogsRequest{},
		"Reading":               Reading{},
		"Logs":                  Logs{},
		"LogLine":               LogLine{},
	} {
		fields, known := schemas[schema]
		if !known {
			t.Errorf("the API has no %s", schema)
			continue
		}
		kind := reflect.TypeOf(value)
		for i := range kind.NumField() {
			field := kind.Field(i)
			name, options, _ := strings.Cut(field.Tag.Get("json"), ",")
			nullable, exists := fields[name]
			if !exists {
				t.Errorf("%s has no field %q", schema, name)
			} else if nullable && field.Type.Kind() != reflect.Pointer && options != "omitempty" {
				t.Errorf("%s.%s can be null, so %s has to be a pointer", schema, name, field.Name)
			}
		}
	}
}
