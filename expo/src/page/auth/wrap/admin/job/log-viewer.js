import { C, useAppContext } from 'snowstream'

const tabs = ['Server', 'Transcode', 'Playback']
const logLabel = (path) => path.split('/').at(-1)

export default function LogViewerPage() {
    const { apiClient } = useAppContext()
    const [logs, setLogs] = C.React.useState(null)
    const [listError, setListError] = C.React.useState(false)
    const [selected, setSelected] = C.React.useState(null)
    const [logContent, setLogContent] = C.React.useState(null)

    C.React.useEffect(() => {
        setListError(false)
        let active = true
        apiClient.getLogPaths().then((response) => {
            if (active) {
                setLogs(response)
            }
        }).catch(() => {
            if (active) {
                setListError(true)
            }
        })
        return () => { active = false }
    }, [apiClient, selected?.refresh])

    C.React.useEffect(() => {
        if (!selected?.title) {
            return
        }
        if ('data' in selected) {
            setLogContent(selected.data || 'This log is empty.')
            return
        }

        let active = true
        setLogContent('Loading log…')
        apiClient.getLog(selected.index, selected.path).then((response) => {
            if (active) {
                setLogContent(response || 'This log is empty.')
            }
        }).catch((error) => {
            if (active) {
                setLogContent(error.err?.response?.data?.detail || 'Unable to read the selected log.')
            }
        })
        return () => { active = false }
    }, [apiClient, selected])

    const refresh = () => setSelected((current) => ({
        ...current,
        refresh: (current?.refresh ?? 0) + 1
    }))

    const chooseLog = (entry) => setSelected((current) => ({ ...entry, refresh: current?.refresh }))

    return (
        <C.SnowView>
            <C.SnowGrid focusStart focusKey="refresh-logs">
                <C.SnowTextButton title="Refresh Logs" onPress={refresh} />
            </C.SnowGrid>
            {listError ? <C.SnowText>Unable to load the log list.</C.SnowText> : null}
            {!logs && !listError ? <C.SnowText>Loading logs…</C.SnowText> : null}
            {logs ? (
                <C.SnowTabs focusKey="log-tabs" headers={tabs}>
                    <C.SnowGrid itemsPerRow={3} items={(logs.server ?? []).map((path, index) => ({ path, index }))} renderItem={(item) => (
                        <C.SnowTextButton title={logLabel(item.path)} onPress={() => chooseLog({ index: item.index, title: item.path })} />
                    )} />
                    {logs.transcode?.length ? (
                        <C.SnowGrid itemsPerRow={3} items={logs.transcode} renderItem={(path) => (
                            <C.SnowTextButton title={logLabel(path)} onPress={() => chooseLog({ path, title: path })} />
                        )} />
                    ) : <C.SnowText>No transcode logs available.</C.SnowText>}
                    {logs.playback?.length ? (
                        <C.SnowGrid itemsPerRow={3} items={logs.playback} renderItem={(item) => (
                            <C.SnowTextButton title={item.key} onPress={() => chooseLog({ title: item.key, data: item.data })} />
                        )} />
                    ) : <C.SnowText>{logs.playback === null ? 'Playback logs are unavailable.' : 'No playback logs available.'}</C.SnowText>}
                </C.SnowTabs>
            ) : null}
            {selected?.title ? <C.SnowLabel>{logLabel(selected.title)}</C.SnowLabel> : null}
            {logContent ? <C.SnowText selectable>{logContent}</C.SnowText> : null}
        </C.SnowView>
    )
}
