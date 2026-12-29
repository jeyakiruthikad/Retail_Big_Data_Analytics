import sys
import csv

mode = sys.argv[1]

if mode == "mapper":
    reader = csv.DictReader(sys.stdin)

    for row in reader:
        try:
            category = row["category"]
            product = row["product_name"]
            store = row["store_id"]
            sales = float(row["quantity"]) * float(row["unit_price"])

            print(f"CATEGORY|{category}\t{sales}")
            print(f"STORE|{store}\t{sales}")
            print(f"PRODUCT|{product}\t{sales}")

        except (ValueError, KeyError):
            continue

elif mode == "reducer":
    current_key = None
    total_sales = 0.0

    for line in sys.stdin:
        line = line.strip()

        if not line:
            continue

        try:
            key, value = line.split("\t", 1)
            value = float(value)

            if current_key == key:
                total_sales += value
            else:
                if current_key is not None:
                    print(f"{current_key}\t{total_sales:.2f}")

                current_key = key
                total_sales = value

        except ValueError:
            continue

    if current_key is not None:
        print(f"{current_key}\t{total_sales:.2f}")
