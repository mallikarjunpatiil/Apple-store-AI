import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Search } from 'lucide-react';

export default function SearchableDropdown({
  options,
  value,
  onChange,
  placeholder = 'Select...',
  searchPlaceholder = 'Search...',
  emptyText = 'No matches found',
  triggerClassName = '',
  menuWidthClass = 'w-64',
  icon: Icon = null,
  iconOnly = false,
  title = '',
  label = null,
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const containerRef = useRef(null);

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter((opt) => {
      const text = `${opt.label || ''} ${opt.sublabel || ''} ${opt.searchText || ''}`.toLowerCase();
      return text.includes(q);
    });
  }, [options, query]);

  const selected = options.find((opt) => opt.value === value);

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        title={title || (selected ? selected.label : placeholder)}
        onClick={() => {
          setOpen((prev) => !prev);
          setQuery('');
        }}
        className={
          iconOnly
            ? `flex items-center justify-center rounded-lg bg-slate-100 p-1.5 text-slate-600 transition hover:bg-slate-200 hover:text-slate-900 ${triggerClassName}`
            : `flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-left transition hover:bg-slate-100 ${triggerClassName}`
        }
      >
        {iconOnly ? (
          Icon && <Icon className="h-4 w-4" />
        ) : (
          <>
            <div className="flex min-w-0 items-center gap-2">
              {Icon && <Icon className="h-4 w-4 shrink-0 text-blue-600" />}
              <div className="min-w-0 flex flex-col">
                {label && (
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 leading-none">
                    {label}
                  </span>
                )}
                <span className="truncate text-xs font-semibold text-slate-800">
                  {selected ? selected.label : placeholder}
                </span>
              </div>
            </div>
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          </>
        )}
      </button>

      {open && (
        <div
          className={`absolute right-0 z-40 mt-1.5 ${menuWidthClass} rounded-xl border border-slate-200 bg-white p-2 shadow-lg`}
        >
          <div className="relative mb-2">
            <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={searchPlaceholder}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-2.5 text-xs focus:border-blue-500 focus:bg-white focus:outline-none"
            />
          </div>
          <div className="max-h-60 space-y-0.5 overflow-y-auto">
            {filtered.length === 0 ? (
              <div className="px-2 py-3 text-center text-[11px] text-slate-400">
                {emptyText}
              </div>
            ) : (
              filtered.map((opt) => {
                const isSelected = opt.value === value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => {
                      onChange(opt.value);
                      setOpen(false);
                    }}
                    className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left transition ${
                      isSelected
                        ? 'bg-blue-50 text-blue-700'
                        : 'text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold">{opt.label}</div>
                      {opt.sublabel && (
                        <div className="truncate text-[10px] text-slate-400">
                          {opt.sublabel}
                        </div>
                      )}
                    </div>
                    {isSelected && <Check className="h-3.5 w-3.5 shrink-0 text-blue-600" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
