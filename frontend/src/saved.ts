import { useState } from 'react'

/** A choice that this browser remembers. */
export function useSaved(name: string, initial: string) {
  const [value, setValue] = useState(() => localStorage.getItem(name) ?? initial)

  function save(value: string) {
    localStorage.setItem(name, value)
    setValue(value)
  }

  return [value, save] as const
}
