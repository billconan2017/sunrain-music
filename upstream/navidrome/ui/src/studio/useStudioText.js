import { useLocale, useTranslate } from 'react-admin'
import { translateMessage, translateNote } from './serviceMessages'

// Translate at render time so changing language never edits a request, job or user-entered value.
export default function useStudioText() {
  const translate = useTranslate()
  const chinese = useLocale().startsWith('zh')
  const t = (key, args) =>
    key ? translate('sunrain.' + key, { _: key, ...args }) : ''
  return {
    t,
    message: chinese ? (text) => text : translateMessage,
    note: chinese ? (text) => text : translateNote,
  }
}
