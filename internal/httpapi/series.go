package httpapi

import (
	"net/http"

	"github.com/hctty27/x-type-center/internal/model"
	"github.com/hctty27/x-type-center/internal/store"
)

func (a *API) withSeries(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		code := r.PathValue("series")
		if code == "" {
			code = "x"
		}
		series, err := a.registry.GetSeries(r.Context(), code)
		if err != nil {
			a.fail(w, err)
			return
		}
		if series.Status != model.StatusActive {
			writeError(w, http.StatusConflict, "series is not active")
			return
		}
		w.Header().Set("X-Type-Registry-Series", series.Code)
		next(w, r.WithContext(store.WithSeries(r.Context(), series)))
	}
}

func (a *API) listSeries(w http.ResponseWriter, r *http.Request) {
	items, err := a.registry.ListSeries(r.Context())
	if err != nil {
		a.fail(w, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items})
}

func (a *API) createSeries(w http.ResponseWriter, r *http.Request) {
	var req model.Series
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	item, err := a.registry.CreateSeries(r.Context(), req)
	if err != nil {
		a.fail(w, err)
		return
	}
	writeJSON(w, http.StatusCreated, item)
}

func (a *API) updateSeries(w http.ResponseWriter, r *http.Request) {
	var req model.Series
	if err := decodeJSON(r, &req); err != nil {
		writeError(w, http.StatusBadRequest, err.Error())
		return
	}
	req.Code = r.PathValue("series")
	item, err := a.registry.UpdateSeries(r.Context(), req)
	if err != nil {
		a.fail(w, err)
		return
	}
	writeJSON(w, http.StatusOK, item)
}
