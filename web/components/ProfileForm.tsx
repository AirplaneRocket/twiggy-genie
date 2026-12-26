"use client";

import { useState } from "react";
import { ALLERGEN_LABEL, ALLERGENS, CITIES, DIETS, Profile } from "@/lib/api";
import { budgetShown } from "@/lib/budget";

export const emptyProfile: Profile = { diet: "veg", allergens: [], city: "Bengaluru", budget: 500, address_line: "" };

const field = "w-full rounded-lg border border-steel-deep bg-paper px-3 py-2 focus:border-ink focus:outline-none";

export function ProfileForm({ value, onChange }: { value: Profile; onChange: (p: Profile) => void }) {
  const [budgetDraft, setBudgetDraft] = useState<string | null>(null);
  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => onChange({ ...value, [k]: v });
  const toggle = (a: string) =>
    set("allergens", value.allergens.includes(a) ? value.allergens.filter((x) => x !== a) : [...value.allergens, a]);

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="city" className="mb-1 block text-sm font-medium">
            City
          </label>
          <select id="city" className={field} value={value.city} onChange={(e) => set("city", e.target.value)}>
            {CITIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="budget" className="mb-1 block text-sm font-medium">
            Budget per order (₹)
          </label>
          <input
            id="budget"
            type="number"
            min={0}
            step={50}
            className={field}
            value={budgetShown(budgetDraft, value.budget)}
            onChange={(e) => {
              setBudgetDraft(e.target.value);
              set("budget", Number(e.target.value || 0));
            }}
          />
        </div>
      </div>

      <div>
        <label htmlFor="address" className="mb-1 block text-sm font-medium">
          Delivery address
        </label>
        <input
          id="address"
          className={field}
          placeholder="Flat, street, area"
          value={value.address_line ?? ""}
          onChange={(e) => set("address_line", e.target.value)}
        />
      </div>

      <fieldset>
        <legend className="mb-2 text-sm font-medium">What do you eat?</legend>
        <div className="flex flex-wrap gap-2">
          {DIETS.map((d) => (
            <label
              key={d.value}
              className={`cursor-pointer rounded-full border px-4 py-1.5 text-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-turmeric ${
                value.diet === d.value ? "border-ink bg-ink text-paper" : "border-steel-deep bg-paper"
              }`}
            >
              <input
                type="radio"
                name="diet"
                value={d.value}
                checked={value.diet === d.value}
                onChange={() => set("diet", d.value)}
                className="sr-only"
              />
              {d.label}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend className="mb-1 text-sm font-medium">Allergies</legend>
        <p className="mb-2 text-sm text-ink-soft">Genie will never add a dish that contains these.</p>
        <div className="flex flex-wrap gap-2">
          {ALLERGENS.map((a) => {
            const on = value.allergens.includes(a);
            return (
              <label
                key={a}
                className={`cursor-pointer rounded-full border px-4 py-1.5 text-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-turmeric ${
                  on ? "border-chilli bg-chilli-soft text-chilli" : "border-steel-deep bg-paper"
                }`}
              >
                <input type="checkbox" checked={on} onChange={() => toggle(a)} className="sr-only" />
                {ALLERGEN_LABEL[a]}
              </label>
            );
          })}
        </div>
      </fieldset>
    </div>
  );
}
