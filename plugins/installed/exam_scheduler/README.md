# Planificator Sesiune Examene (`exam_scheduler`)

Plugin independent pentru programarea exactă a sesiunii de examene (Branch-and-Bound în Python pur, fără dependențe externe).

## Rulare locală

```bash
# 1. Backend Flask
.venv/bin/python app.py

# 2. Frontend Vite (într-un alt terminal)
cd frontend && npm run dev
```

Deschideți aplicația și selectați tab-ul **Sesiune Examene** din bara de navigare. Pluginul poate fi activat/dezactivat din **Admin → Plugins**.

## Formate de date acceptate

- **JSON**: obiect `{ "exams": [...], "rooms": [...], "calendar": {...} }` sau listă de examene `[...]`.
- **CSV**: UTF-8 (cu sau fără BOM), separator `,` sau `;`, antete în română (`id;disciplină;grupe;profesor;studenți;durată;dotări`) sau engleză (`id,subject,groups,professor,students,duration_minutes,required_equipment`). Grupele și dotările multiple se separă cu `|` sau `,`.

## Endpoint-uri API (`/api/plugins/exam_scheduler`)

- `GET /scenarios` – returnează cele 3 scenarii demo.
- `GET /scenarios/<id>/csv` – descarcă examenele scenariului în format CSV.
- `POST /validate` – validează datele JSON/CSV înainte de calcul.
- `GET /availability?from=YYYY-MM-DD&to=YYYY-MM-DD` – interoghează `/availability-data.json` în ferestre de maximum 7 zile (fail-closed pe `503`).
- `POST /solve` – rulează solver-ul exact; returnează `200` cu orarul și diff-urile sau `409` (`invalid_pins`) dacă o programare fixată devine invalidă.

## Cele 3 scenarii demo

1. **Sesiunea completă** (`full_session`): 24 examene, 12 grupe, 8 săli, 5 zile. `EX-01` (60 studenți) și `EX-02` (75 studenți) sunt permise doar în același interval; solver-ul alocă 75 → sala de 80 (`D-204`) și 60 → sala de 60 (`D-101`).
2. **Un examen nu încape** (`one_exam_too_large`): `EX-24` are 110 studenți (> maxim 80); 23/24 sunt programate, iar `EX-24` apare separat cu motivul concret de capacitate.
3. **Se închide o sală** (`room_closed`): fixați `EX-01`, închideți sala unui examen nefixat (`EX-03`) și recalculați; `EX-01` rămâne pe loc, iar `EX-03` este mutat și evidențiat cu diff.
