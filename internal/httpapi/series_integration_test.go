package httpapi

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	mysqlDriver "github.com/go-sql-driver/mysql"
	"github.com/hctty27/x-type-center/internal/model"
	"github.com/hctty27/x-type-center/internal/service"
	"github.com/hctty27/x-type-center/internal/store"
)

func TestSeriesRouteRegistration(t *testing.T) {
	api := New(nil, "", "", nil, BuildInfo{}, slog.Default())
	_ = api.Routes(http.NotFoundHandler())
}

func TestScopedSkillWriteRecognition(t *testing.T) {
	for _, path := range []string{
		"/api/v1/series/fengshen/types/allocate",
		"/api/v1/series/fengshen/types/allocate-batch",
		"/api/v1/series/fengshen/types/1/revoke",
		"/api/v1/series/fengshen/allocations/alloc_test/revoke",
	} {
		if !isSkillWriteRequest(httptest.NewRequest(http.MethodPost, path, nil)) {
			t.Fatalf("not recognized as a write: %s", path)
		}
	}
}

// Run only against a dedicated, disposable MySQL database ending in _test.
// The migration and test leave test records in that database.
func TestSeriesIsolationMySQL(t *testing.T) {
	dsn := os.Getenv("TYPE_REGISTRY_TEST_DSN")
	if dsn == "" {
		t.Skip("set TYPE_REGISTRY_TEST_DSN to a disposable MySQL database")
	}
	cfg, err := mysqlDriver.ParseDSN(dsn)
	if err != nil || !strings.HasSuffix(cfg.DBName, "_test") {
		t.Fatal("TYPE_REGISTRY_TEST_DSN must identify a database ending in _test")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	db, err := store.Open(ctx, dsn, 10, 5, time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	if err := db.Migrate(ctx); err != nil {
		t.Fatal(err)
	}

	api := New(service.NewRegistry(db), "", "", nil, BuildInfo{}, slog.Default())
	handler := api.Routes(http.NotFoundHandler())
	call := func(method, path string, payload any, want int, dst any) {
		t.Helper()
		var body bytes.Buffer
		if payload != nil {
			if err := json.NewEncoder(&body).Encode(payload); err != nil {
				t.Fatal(err)
			}
		}
		req := httptest.NewRequest(method, path, &body).WithContext(ctx)
		req.Header.Set("Content-Type", "application/json")
		res := httptest.NewRecorder()
		handler.ServeHTTP(res, req)
		if res.Code != want {
			t.Fatalf("%s %s: status %d, want %d: %s", method, path, res.Code, want, res.Body.String())
		}
		if dst != nil {
			if err := json.Unmarshal(res.Body.Bytes(), dst); err != nil {
				t.Fatal(err)
			}
		}
	}

	suffix := fmt.Sprint(time.Now().UnixNano())
	other := "test_" + suffix
	namespace := "TestType_" + suffix
	project := "Project_" + suffix
	alias := "Alias_" + suffix
	x := "/api/v1/series/x"
	y := "/api/v1/series/" + other
	call("POST", "/api/v1/series", map[string]any{"code": other, "name": other}, 201, nil)
	for _, prefix := range []string{x, y} {
		call("POST", prefix+"/namespaces", map[string]any{"code": namespace, "displayName": namespace, "startValue": 1}, 201, nil)
		call("POST", prefix+"/namespaces/"+namespace+"/aliases", map[string]any{"alias": alias}, 201, nil)
		var resolved model.NamespaceResolveResult
		call("GET", prefix+"/namespaces/resolve?q="+alias, nil, 200, &resolved)
		if !resolved.Matched || resolved.Namespace == nil || resolved.Namespace.Code != namespace {
			t.Fatalf("alias did not resolve in %s: %+v", prefix, resolved)
		}
	}
	var first, second model.TypeEntry
	call("POST", "/api/v1/types/allocate", map[string]any{"namespace": namespace, "project": project, "symbol": "SAME_SYMBOL"}, 201, &first)
	call("POST", y+"/types/allocate", map[string]any{"namespace": namespace, "project": project, "symbol": "SAME_SYMBOL"}, 201, &second)
	if first.NamespaceID == second.NamespaceID || first.Value != 1 || second.Value != 1 {
		t.Fatalf("independent allocation failed: %+v %+v", first, second)
	}
	for _, item := range []struct {
		prefix string
		entry  model.TypeEntry
	}{{x, first}, {y, second}} {
		var result model.SearchResult
		call("GET", item.prefix+"/types/search?namespace="+namespace, nil, 200, &result)
		if result.Total != 1 || len(result.Items) != 1 || result.Items[0].ID != item.entry.ID {
			t.Fatalf("search is not isolated: %+v", result)
		}
		var valid model.ValidationResult
		call("POST", item.prefix+"/types/validate", map[string]any{"namespace": namespace, "value": 1, "symbol": "SAME_SYMBOL", "project": project}, 200, &valid)
		if !valid.Valid || valid.Entry == nil || valid.Entry.ID != item.entry.ID {
			t.Fatalf("validation is not isolated: %+v", valid)
		}
	}
	call("POST", y+fmt.Sprintf("/types/%d/revoke", first.ID), map[string]any{}, 404, nil)
	call("POST", x+"/allocations/"+second.AllocationID+"/revoke", map[string]any{}, 404, nil)
	call("POST", y+fmt.Sprintf("/types/%d/revoke", second.ID), map[string]any{}, 200, nil)
	var reused model.TypeEntry
	call("POST", y+"/types/allocate", map[string]any{"namespace": namespace, "symbol": "REUSED_SYMBOL"}, 201, &reused)
	if reused.Value != 1 {
		t.Fatalf("revoked value not reused: %+v", reused)
	}
	if err := db.Migrate(ctx); err != nil {
		t.Fatalf("repeated migration failed: %v", err)
	}
	var after model.SearchResult
	call("GET", x+"/types/search?namespace="+namespace, nil, 200, &after)
	if after.Total != 1 || len(after.Items) != 1 || after.Items[0].Status != model.StatusActive {
		t.Fatalf("other series changed X data: %+v", after)
	}
	var projects struct {
		Items []model.Project `json:"items"`
	}
	call("GET", y+"/projects", nil, 200, &projects)
	if len(projects.Items) != 1 || projects.Items[0].Name != project {
		t.Fatalf("X seed projects leaked: %+v", projects)
	}
	call("PUT", "/api/v1/series/"+other, map[string]any{"name": other, "status": "DEPRECATED"}, 200, nil)
	call("GET", y+"/namespaces", nil, 409, nil)
	call("GET", "/api/v1/series/not_registered_"+suffix+"/namespaces", nil, 404, nil)
}
