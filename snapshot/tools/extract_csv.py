
import os
import csv


def extract_csv_content(
    csv_path: str,
    output_dir: str = "output",
    column_name: str = "content"
):
    # 创建输出目录
    os.makedirs(output_dir, exist_ok=True)

    # 自动识别 CSV 分隔符
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(8192)
        f.seek(0)

        try:
            dialect = csv.Sniffer().sniff(
                sample,
                delimiters=",;\t|"
            )
        except csv.Error:
            dialect = csv.excel

        reader = csv.reader(f, dialect)

        # 读取表头
        headers = next(reader, None)

        if not headers:
            raise ValueError("CSV 文件为空")

        headers = [h.strip() for h in headers]

        if column_name not in headers:
            raise ValueError(
                f"找不到 {column_name} 列，"
                f"当前列名：{headers}"
            )

        content_index = headers.index(column_name)
        count = 0

        # 遍历数据
        for row in reader:

            if not row:
                continue

            # 正常提取 content
            if content_index < len(row):
                content = row[content_index]

                # 如果 content 是最后一列，
                # 将多余字段合并，避免丢失未正确引用的逗号内容
                if content_index == len(headers) - 1:
                    content = dialect.delimiter.join(
                        row[content_index:]
                    )
            else:
                continue

            if not content.strip():
                continue

            count += 1

            file_path = os.path.join(
                output_dir,
                f"content_{count}.md"
            )

            with open(file_path, "w", encoding="utf-8") as out:
                out.write(content)

    print("提取完成！")
    print(f"成功提取：{count} 条")
    print(f"保存位置：{os.path.abspath(output_dir)}")


if __name__ == "__main__":

    extract_csv_content(
        csv_path=r"C:\workspace\inputs\dataset_a\test_v2\test_v2.csv",
        # 重建落点；在用正典副本是 workspace/inputs/dataset_inputs（全量哈希一致）
        output_dir=r"C:\workspace\inputs\dataset_a\new_dataset_input",
        column_name="content"
    )
