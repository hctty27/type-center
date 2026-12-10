package httpapi

import (
	"bytes"
	"context"
	"database/sql"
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
	// Same requestId and payload are idempotent, including across restarts.
	idempotent := namespace + "_Idempotent"
	for _, prefix := range []string{x, y} {
		call("POST", prefix+"/namespaces", map[string]any{"code": idempotent, "displayName": idempotent}, 201, nil)
	}
	payload := map[string]any{"namespace": idempotent, "count": 2, "requestId": "same_request_" + suffix}
	var original, replay, separate model.AllocateBatchResult
	call("POST", x+"/types/allocate-batch", payload, 201, &original)
	call("POST", x+"/types/allocate-batch", payload, 201, &replay)
	if original.AllocationID != replay.AllocationID || original.Items[0].ID != replay.Items[0].ID {
		t.Fatalf("request replay allocated twice: %+v %+v", original, replay)
	}
	call("POST", y+"/types/allocate-batch", payload, 201, &separate)
	if original.AllocationID == separate.AllocationID || separate.Values[0] != 1 {
		t.Fatal("request key leaked across series")
	}
	call("POST", x+"/types/allocate-batch", map[string]any{"namespace": idempotent, "count": 3, "requestId": "same_request_" + suffix}, 409, nil)
	if err := db.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	call("POST", x+"/types/allocate-batch", payload, 201, &replay)
	if original.AllocationID != replay.AllocationID {
		t.Fatal("request key lost after migration")
	}
	call("POST", x+"/allocations/"+original.AllocationID+"/revoke", map[string]any{}, 200, nil)
	call("POST", x+"/types/allocate-batch", payload, 409, nil)
	// Concurrent allocations within and across series must each produce unique values.
	for _, prefix := range []string{x, y} {
		call("POST", prefix+"/namespaces", map[string]any{"code": namespace + "_Concurrent", "displayName": namespace + "_Concurrent"}, 201, nil)
	}
	const workers = 12
	type allocationResult struct {
		series int
		value  int64
		err    error
	}
	results := make(chan allocationResult, workers*2)
	for i, prefix := range []string{x, y} {
		for range workers {
			go func(series int, path string) {
				payload, _ := json.Marshal(map[string]any{"namespace": namespace + "_Concurrent"})
				req := httptest.NewRequest(http.MethodPost, path+"/types/allocate", bytes.NewReader(payload)).WithContext(ctx)
				res := httptest.NewRecorder()
				handler.ServeHTTP(res, req)
				var item model.TypeEntry
				err := json.Unmarshal(res.Body.Bytes(), &item)
				if res.Code != http.StatusCreated {
					err = fmt.Errorf("status %d: %s", res.Code, res.Body.String())
				}
				results <- allocationResult{series: series, value: item.Value, err: err}
			}(i, prefix)
		}
	}
	seen := []map[int64]bool{{}, {}}
	for range workers * 2 {
		item := <-results
		if item.err != nil {
			t.Error(item.err)
			continue
		}
		if item.value < 1 || item.value > workers || seen[item.series][item.value] {
			t.Errorf("invalid or duplicate concurrent allocation: %+v", item)
		}
		seen[item.series][item.value] = true
	}
	for i, values := range seen {
		if len(values) != workers {
			t.Errorf("series %d allocated %d values, want %d", i, len(values), workers)
		}
	}
	call("PUT", "/api/v1/series/"+other, map[string]any{"name": other, "status": "DEPRECATED"}, 200, nil)
	call("GET", y+"/namespaces", nil, 409, nil)
	call("GET", "/api/v1/series/not_registered_"+suffix+"/namespaces", nil, 404, nil)
}

func TestSeriesLegacyMigrationMySQL(t *testing.T) {
	dsn := os.Getenv("TYPE_REGISTRY_LEGACY_TEST_DSN")
	if dsn == "" {
		t.Skip("set TYPE_REGISTRY_LEGACY_TEST_DSN to a disposable database initialized with schema_v1_1.sql")
	}
	cfg, err := mysqlDriver.ParseDSN(dsn)
	if err != nil || !strings.HasSuffix(cfg.DBName, "_test") {
		t.Fatal("legacy DSN must identify a database ending in _test")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	raw, err := sql.Open("mysql", dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer raw.Close()
	exec := func(query string) {
		t.Helper()
		if _, err := raw.ExecContext(ctx, query); err != nil {
			t.Fatal(err)
		}
	}
	// The fixture mirrors the old production schema and uses fixed synthetic rows.
	exec(`INSERT INTO type_namespaces(id, code, display_name, next_value, aliases, reserved_ranges)
		VALUES (100, 'LegacyRankType', 'Legacy Rank', 44,
		JSON_ARRAY(JSON_OBJECT('id', 1, 'namespaceId', 100, 'alias', 'LegacyAlias')),
		JSON_ARRAY(JSON_OBJECT('id', 1, 'namespaceId', 100, 'startValue', 50, 'endValue', 60, 'project', 'LegacyProject')))`)
	exec(`INSERT INTO projects(id, name) VALUES (100, 'LegacyProject')`)
	exec(`INSERT INTO type_entries(id, namespace_id, value, symbol, project, allocation_id, status, revoked_by, revoked_at)
		VALUES (100, 100, 42, 'LEGACY_ACTIVE', 'LegacyProject', 'legacy_active', 'ACTIVE', '', NULL),
		(101, 100, 43, 'LEGACY_REVOKED', 'LegacyProject', 'legacy_revoked', 'REVOKED', 'legacy_user', CURRENT_TIMESTAMP(6))`)
	db, err := store.Open(ctx, dsn, 10, 5, time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	for range 2 {
		if err := db.Migrate(ctx); err != nil {
			t.Fatal(err)
		}
	}
	x, err := db.GetSeries(ctx, "x")
	if err != nil {
		t.Fatal(err)
	}
	fengshen, err := db.GetSeries(ctx, "fengshen")
	if err != nil {
		t.Fatal(err)
	}
	xCtx := store.WithSeries(ctx, x)
	fCtx := store.WithSeries(ctx, fengshen)
	ns, err := db.GetNamespace(xCtx, "LegacyRankType")
	if err != nil || ns.ID != 100 || ns.UsedCount != 1 || ns.NextValue != 43 {
		t.Fatalf("legacy namespace changed: %+v, err=%v", ns, err)
	}
	aliases, err := db.ListNamespaceAliases(xCtx, ns.ID)
	if err != nil || len(aliases) != 1 || aliases[0].Alias != "LegacyAlias" {
		t.Fatalf("legacy aliases changed: %+v, err=%v", aliases, err)
	}
	ranges, err := db.ListReservedRanges(xCtx, ns.ID)
	if err != nil || len(ranges) != 1 || ranges[0].StartValue != 50 || ranges[0].EndValue != 60 || ranges[0].Project != "LegacyProject" {
		t.Fatalf("legacy ranges changed: %+v, err=%v", ranges, err)
	}
	active, err := db.GetEntryByID(xCtx, 100)
	if err != nil || active.Value != 42 || active.Symbol != "LEGACY_ACTIVE" || active.Project != "LegacyProject" || active.AllocationID != "legacy_active" || active.Status != model.StatusActive {
		t.Fatalf("active history changed: %+v, err=%v", active, err)
	}
	revoked, err := db.GetEntryByID(xCtx, 101)
	if err != nil || revoked.Value != 43 || revoked.Status != model.StatusRevoked || revoked.RevokedAt == nil || revoked.RevokedBy != "legacy_user" || revoked.AllocationID != "legacy_revoked" {
		t.Fatalf("revoked history changed: %+v, err=%v", revoked, err)
	}
	projects, err := db.ListProjects(xCtx)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, p := range projects {
		if p.Name == "LegacyProject" && p.ID == 100 {
			found = true
		}
	}
	if !found {
		t.Fatal("legacy project ID was not preserved")
	}
	fNamespaces, err := db.ListNamespaces(fCtx)
	if err != nil || len(fNamespaces) != 0 {
		t.Fatalf("legacy namespaces leaked: %+v, err=%v", fNamespaces, err)
	}
	fProjects, err := db.ListProjects(fCtx)
	if err != nil || len(fProjects) != 0 {
		t.Fatalf("legacy projects leaked: %+v, err=%v", fProjects, err)
	}
	reused, err := db.Allocate(xCtx, model.AllocateRequest{Namespace: ns.Code, Symbol: "AFTER_MIGRATION"})
	if err != nil || reused.Value != 43 {
		t.Fatalf("legacy revoked value not reusable: %+v, err=%v", reused, err)
	}
}
