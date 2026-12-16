import type { ComponentProps } from 'react'

export function Button(props: ComponentProps<'button'>) {
  return (
    <button
      type="button"
      {...props}
      className="rounded bg-blue-700 px-4 py-2 font-medium text-white enabled:hover:bg-blue-800 disabled:opacity-50"
    />
  )
}
