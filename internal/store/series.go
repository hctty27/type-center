package store

import (
	"context"
	"database/sql"
	"errors"
	"fmt"

	"github.com/hctty27/x-type-center/internal/model"
)

type seriesContextKey struct{}

// WithSeries binds a request to a registry space; existing callers default to X.
func WithSeries(ctx context.Context, series model.Series) context.Context {
	return context.WithValue(ctx, seriesContextKey{}, series)
}

func CurrentSeries(ctx context.Context) model.Series {
	if series, ok := ctx.Value(seriesContextKey{}).(model.Series); ok {
		return series
	}
	return model.Series{ID: 1, Code: "x", Name: "X系列", Status: model.StatusActive}
}

func seriesID(ctx context.Context) int64 {
	return CurrentSeries(ctx).ID
}

func (s *MySQL) upgradeSeriesSchema(ctx context.Context) error {
	var id int64
	if err := s.db.QueryRowContext(ctx, "SELECT id FROM series WHERE code = 'x'").Scan(&id); err != nil {
		return err
	}
	if id != 1 {
		return fmt.Errorf("default X series must have id 1, got %d", id)
	}
	for _, table := range []struct {
		name, oldIndex, newIndex, key, constraint string
	}{
		{"type_namespaces", "uk_namespace_code", "uk_series_namespace_code", "code", "fk_namespaces_series"},
		{"projects", "uk_project_name", "uk_series_project_name", "name", "fk_projects_series"},
	} {
		if err := s.ensureColumn(ctx, table.name, "series_id", fmt.Sprintf(
			"ALTER TABLE %s ADD COLUMN series_id BIGINT NOT NULL DEFAULT 1, ADD CONSTRAINT %s FOREIGN KEY (series_id) REFERENCES series(id)", table.name, table.constraint)); err != nil {
			return err
		}
		if err := s.ensureIndex(ctx, table.name, table.newIndex, fmt.Sprintf(
			"CREATE UNIQUE INDEX %s ON %s(series_id, %s)", table.newIndex, table.name, table.key)); err != nil {
			return err
		}
		if err := s.dropIndexIfExists(ctx, table.name, table.oldIndex); err != nil {
			return err
		}
	}
	_, err := s.db.ExecContext(ctx, `INSERT IGNORE INTO projects(series_id, name) VALUES
(1, 'XH2'),
    (1, 'XH2-1'),
    (1, '7.3.2版本'),
    (1, '混沌灵域2'),
    (1, 'XJ-1'),
    (1, 'XJ-1 1.3'),
    (1, '7.4.1'),
    (1, 'XJ-1 1.4'),
    (1, '7.4.2'),
    (1, '7.5.2'),
    (1, 'XL1-1'),
    (1, 'X-IAA'),
    (1, 'XH-3-1'),
    (1, 'XL2-1'),
    (1, 'XJ-2'),
    (1, 'XH2-3'),
    (1, '7.9.1')`)
	return err
}

func scanSeries(row scanner) (model.Series, error) {
	var item model.Series
	err := row.Scan(&item.ID, &item.Code, &item.Name, &item.Description, &item.Status)
	if errors.Is(err, sql.ErrNoRows) {
		return item, ErrNotFound
	}
	return item, err
}

func (s *MySQL) ListSeries(ctx context.Context) ([]model.Series, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id, code, name, description, status FROM series ORDER BY id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []model.Series{}
	for rows.Next() {
		item, err := scanSeries(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s *MySQL) GetSeries(ctx context.Context, code string) (model.Series, error) {
	return scanSeries(s.db.QueryRowContext(ctx, "SELECT id, code, name, description, status FROM series WHERE code = ?", code))
}

func (s *MySQL) CreateSeries(ctx context.Context, req model.Series) (model.Series, error) {
	_, err := s.db.ExecContext(ctx, "INSERT INTO series(code, name, description) VALUES (?, ?, ?)", req.Code, req.Name, req.Description)
	if isDuplicateKey(err) {
		return model.Series{}, fmt.Errorf("%w: series code already exists", ErrConflict)
	}
	if err != nil {
		return model.Series{}, err
	}
	return s.GetSeries(ctx, req.Code)
}

func (s *MySQL) UpdateSeries(ctx context.Context, req model.Series) (model.Series, error) {
	if _, err := s.GetSeries(ctx, req.Code); err != nil {
		return model.Series{}, err
	}
	_, err := s.db.ExecContext(ctx, "UPDATE series SET name = ?, description = ?, status = ? WHERE code = ?", req.Name, req.Description, req.Status, req.Code)
	if err != nil {
		return model.Series{}, err
	}
	return s.GetSeries(ctx, req.Code)
}
