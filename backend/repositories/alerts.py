"""Read and manage service alerts with server priority and optional scope."""

import secrets


def list_alerts(pool, route_id=None, vehicle_id=None):
    clauses = ["active = TRUE"]
    params = []
    if route_id:
        clauses.append("(route_id = %s OR route_id IS NULL)")
        params.append(route_id)
    if vehicle_id:
        clauses.append("(vehicle_id = %s OR vehicle_id IS NULL)")
        params.append(vehicle_id)

    query = f"""
        SELECT alert_id, route_id, vehicle_id, type, message,
               severity, created_at, active
        FROM alerts
        WHERE {" AND ".join(clauses)}
        ORDER BY
            CASE severity WHEN 'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END,
            created_at DESC;
    """

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, tuple(params))
            rows = cur.fetchall()
    return rows


def create_alert(pool, route_id, vehicle_id, alert_type, message, severity):
    alert_id = f"alert-{secrets.token_hex(6)}"
    query = """
        INSERT INTO alerts (
            alert_id, route_id, vehicle_id, type, message, severity, active, resolved_at
        ) VALUES (%s, %s, %s, %s, %s, %s, TRUE, NULL)
        RETURNING alert_id, route_id, vehicle_id, type, message, severity, created_at, active;
    """
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (alert_id, route_id, vehicle_id, alert_type, message, severity))
            row = cur.fetchone()
        conn.commit()
    return {
        "alert_id": row[0],
        "route_id": row[1],
        "vehicle_id": row[2],
        "type": row[3],
        "message": row[4],
        "severity": row[5],
        "created_at": row[6].isoformat().replace("+00:00", "Z"),
        "active": row[7],
    }


def resolve_alert(pool, alert_id):
    query = """
        UPDATE alerts
        SET active = FALSE, resolved_at = NOW()
        WHERE alert_id = %s AND active = TRUE
        RETURNING alert_id;
    """
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (alert_id,))
            updated = cur.fetchone() is not None
        conn.commit()
    return updated
