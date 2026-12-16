import type { ComponentProps } from 'react'

export function Button(props: ComponentProps<'button'>) {
  return (
    <button
      type="button"
      {...props}
      className="min-h-11 bg-ink px-5 font-bold text-paper enabled:hover:opacity-85 disabled:opacity-45"
    />
  )
}
