// 품목구분에 맞는 공급처만 고르는 칸. 매핑 테이블과 공급처 매핑 화면이 함께 쓴다.
import type { Supplier } from "../api";
import { Select } from "./ui";

export const CATS = ["농산", "청과", "수산", "공산", "축산", "잡곡"];
export const STOCK = "재고";

/** '공산(풀무원), 농산' → ['공산', '농산'] (서버의 split_categories 와 같은 규칙) */
export const splitCats = (text: string) =>
  (text ?? "").replace(/\([^)]*\)/g, "").split(/[,/·]/).map((x) => x.trim()).filter(Boolean);

/** 품목구분에 맞는, 사용 중인 공급처. 구분이 비어 있으면 전체. */
export const suppliersFor = (sups: Supplier[], category: string) =>
  sups.filter((s) => s.active && s.name !== STOCK && (!category || splitCats(s.category).includes(category)));

type Props = {
  sups: Supplier[];
  category: string;
  value: number | null;
  valueName: string;
  stockOk: boolean;
  /** table: 공급처 이름 뒤에 '+ 재고'를 붙여 보여준다 / line: 이번 달 '재고'를 따로 고를 수 있다 */
  mode: "table" | "line";
  onPick: (supplierId: number) => void;
};

export function SupplierPick({ sups, category, value, valueName, stockOk, mode, onPick }: Props) {
  const list = suppliersFor(sups, category);
  const stock = sups.find((s) => s.name === STOCK);
  const showStock = mode === "line" && stock && (stockOk || value === stock.id);
  const listed = !value || list.some((s) => s.id === value) || (showStock && value === stock.id);
  const deleted = value ? !sups.some((s) => s.id === value && s.active) : false;
  const plus = mode === "table" && stockOk ? " + 재고" : "";
  return (
    <Select
      aria-label="공급처"
      value={value ?? 0}
      onChange={(e) => onPick(Number(e.target.value))}
      className={`${mode === "table" ? "w-44" : "w-40"} ${value && !deleted ? "" : "border-bad"}`}
    >
      <option value={0}>{list.length ? (mode === "table" ? "— 미확정 —" : "— 미지정 —") : "공급처 없음(기준정보에서 추가)"}</option>
      {!listed && <option value={value!}>{valueName}{plus} {deleted ? "(삭제됨)" : "(다른 구분)"}</option>}
      {list.map((s) => <option key={s.id} value={s.id}>{s.name}{plus}</option>)}
      {showStock && <option value={stock.id}>재고 (이번 달만)</option>}
    </Select>
  );
}

/** 품목구분 + '재고 사용' 체크 */
export function CategoryPick({ category, stockOk, onCategory, onStock }: {
  category: string; stockOk: boolean; onCategory: (c: string) => void; onStock: (on: boolean) => void;
}) {
  return (
    <div className="flex flex-col gap-1 whitespace-nowrap">
      <Select aria-label="품목구분" value={category} onChange={(e) => onCategory(e.target.value)} className="w-20">
        <option value="">-</option>
        {CATS.map((c) => <option key={c}>{c}</option>)}
      </Select>
      <label className="flex items-center gap-1 text-[12px] text-ink-2" title="재고를 쓸 수 있는 품목이면 체크하세요">
        <input type="checkbox" checked={stockOk} onChange={(e) => onStock(e.target.checked)} />
        재고 사용
      </label>
    </div>
  );
}
