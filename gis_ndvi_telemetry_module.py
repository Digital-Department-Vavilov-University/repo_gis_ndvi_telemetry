#!/usr/bin/env python3
import argparse
import csv
import json
from pathlib import Path


def parse_args():
    p = argparse.ArgumentParser(description='Интеграция NDVI и телеметрии БАС для ГИС-модуля')
    p.add_argument('--ndvi', default='../data/ndvi_zones.csv', help='CSV с зонами NDVI')
    p.add_argument('--telemetry', default='../data/telemetry_log.csv', help='CSV с телеметрией')
    p.add_argument('--output-dir', default='results', help='Папка результатов')
    return p.parse_args()


def read_csv(path: Path):
    with path.open('r', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def to_float(row, keys):
    for key in keys:
        row[key] = float(row[key])
    return row


def ndvi_status(ndvi):
    if ndvi < 0.40:
        return 'критическая зона'
    if ndvi < 0.50:
        return 'зона риска'
    if ndvi < 0.65:
        return 'контрольная зона'
    return 'стабильная зона'


def priority_score(ndvi, coverage_quality, altitude, speed, stress_flag):
    ndvi_risk = 1.0 - ndvi
    telemetry_penalty = (1.0 - coverage_quality) * 0.45
    altitude_penalty = abs(60.0 - altitude) / 60.0 * 0.15
    speed_penalty = abs(11.0 - speed) / 11.0 * 0.10
    stress_bonus = 0.20 if stress_flag >= 1 else 0.0
    score = ndvi_risk * 0.55 + telemetry_penalty + altitude_penalty + speed_penalty + stress_bonus
    return round(min(max(score, 0.0), 1.0), 4)


def decision_by_score(score, status):
    if score >= 0.72:
        return 'Немедленно провести повторное обследование и подготовить корректирующие сельхозмероприятия', 'высокий'
    if score >= 0.50:
        return 'Запланировать приоритетное дообследование и уточнить технологическое состояние участка', 'средний'
    if status == 'контрольная зона':
        return 'Сохранить участок в режиме наблюдения и проверить динамику на следующем цикле мониторинга', 'средний'
    return 'Продолжать штатный мониторинг и использовать данные для накопления истории наблюдений', 'низкий'


def merge_data(ndvi_rows, telemetry_rows):
    telemetry_by_zone = {row['zone_id']: row for row in telemetry_rows}
    merged = []
    for row in ndvi_rows:
        zone_id = row['zone_id']
        if zone_id not in telemetry_by_zone:
            continue
        tel = telemetry_by_zone[zone_id]
        item = {
            'zone_id': zone_id,
            'lat': float(row['lat']),
            'lon': float(row['lon']),
            'ndvi': float(row['ndvi']),
            'stress_flag': int(row['stress_flag']),
            'notes': row['notes'],
            'mission_id': tel['mission_id'],
            'flight_time_s': float(tel['flight_time_s']),
            'altitude_m': float(tel['altitude_m']),
            'speed_mps': float(tel['speed_mps']),
            'coverage_quality': float(tel['coverage_quality']),
            'battery_drop_pct': float(tel['battery_drop_pct'])
        }
        item['zone_status'] = ndvi_status(item['ndvi'])
        item['priority_score'] = priority_score(item['ndvi'], item['coverage_quality'], item['altitude_m'], item['speed_mps'], item['stress_flag'])
        decision, priority = decision_by_score(item['priority_score'], item['zone_status'])
        item['decision'] = decision
        item['priority'] = priority
        merged.append(item)
    return merged


def write_csv(rows, out_path: Path):
    if not rows:
        return
    with out_path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def write_json(rows, out_path: Path):
    payload = {
        'project': 'Разработка ГИС-модуля интеграции аэросъёмки, NDVI и телеметрии',
        'features': [
            {
                'zone_id': row['zone_id'],
                'lat': row['lat'],
                'lon': row['lon'],
                'status': row['zone_status'],
                'priority': row['priority'],
                'priority_score': row['priority_score'],
                'mission_id': row['mission_id'],
                'ndvi': row['ndvi'],
                'coverage_quality': row['coverage_quality'],
                'decision': row['decision']
            }
            for row in rows
        ]
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def write_summary(rows, out_path: Path):
    summary = {
        'zones_total': len(rows),
        'high_priority': sum(1 for r in rows if r['priority'] == 'высокий'),
        'medium_priority': sum(1 for r in rows if r['priority'] == 'средний'),
        'low_priority': sum(1 for r in rows if r['priority'] == 'низкий'),
        'mean_priority_score': round(sum(r['priority_score'] for r in rows) / len(rows), 4) if rows else 0
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    args = parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ndvi_rows = [to_float(r, ['lat', 'lon', 'ndvi']) for r in read_csv(Path(args.ndvi))]
    telemetry_rows = [to_float(r, ['flight_time_s', 'altitude_m', 'speed_mps', 'coverage_quality', 'battery_drop_pct']) for r in read_csv(Path(args.telemetry))]
    for r in ndvi_rows:
        r['stress_flag'] = int(float(r['stress_flag']))
    merged = merge_data(ndvi_rows, telemetry_rows)
    write_csv(merged, out_dir / 'integrated_zone_analysis.csv')
    write_json(merged, out_dir / 'gis_priority_layers.json')
    write_summary(merged, out_dir / 'module_summary.json')
    print('Готово')
    print(f'Проанализировано зон: {len(merged)}')
    print(f'Результаты сохранены в: {out_dir.resolve()}')


if __name__ == '__main__':
    main()
