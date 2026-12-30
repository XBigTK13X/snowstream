import Snow from '@snowsuite/expo-snowui'
import { C, useAppContext } from 'snowstream'

const parseBoolParam = (paramValue, defaultValue) => {
    if (paramValue === 'true' || paramValue === true) {
        return true
    }
    if (paramValue === 'false' || paramValue === false) {
        return false
    }
    return defaultValue
}

const styles = {
    highlightedJobButton: {
        backgroundColor: '#2e7d32'
    },
    presetButton: {
        backgroundColor: '#515ea8'
    },
    fieldLabel: {
        width: 250
    }
}

export default function ShelfEditPage() {
    const { navPush, currentRoute } = Snow.useSnowContext()
    const { apiClient, routes } = useAppContext()
    const [highlightedJob, setHighlightedJob] = C.React.useState(null)
    const [actionStatus, setActionStatus] = C.React.useState(null)
    const actionRunning = C.React.useRef(false)

    const [form, setForm] = C.React.useState({
        episodeOrder: currentRoute.routeParams.episodeOrder ?? '',
        extractOnly: parseBoolParam(currentRoute.routeParams.extractOnly, false),
        metadataId: currentRoute.routeParams.metadataId ?? '',
        metadataSource: currentRoute.routeParams.metadataSource ?? '',
        seasonOrder: currentRoute.routeParams.seasonOrder ?? '',
        skipExisting: parseBoolParam(currentRoute.routeParams.skipExisting, true),
        targetDirectory: currentRoute.routeParams.targetDirectory ?? '',
        targetId: currentRoute.routeParams.targetId ?? '',
        targetKind: currentRoute.routeParams.targetKind ?? '',
        updateImages: parseBoolParam(currentRoute.routeParams.updateImages, true),
        updateMetadata: parseBoolParam(currentRoute.routeParams.updateMetadata, true),
        updateVideos: parseBoolParam(currentRoute.routeParams.updateVideos, false),
    })
    const formRef = C.React.useRef(form)

    C.React.useEffect(() => {
        formRef.current = form
    })

    const createJob = (apiCall) => {
        let params = {}
        if (formRef.current.episodeOrder !== '') {
            params.episodeOrder = formRef.current.episodeOrder
        }
        if (formRef.current.extractOnly !== '') {
            params.extractOnly = formRef.current.extractOnly
        }
        if (formRef.current.metadataId !== '') {
            params.metadataId = formRef.current.metadataId
        }
        if (formRef.current.metadataSource !== '') {
            params.metadataSource = formRef.current.metadataSource
        }
        if (formRef.current.seasonOrder !== '') {
            params.seasonOrder = formRef.current.seasonOrder
        }
        if (formRef.current.skipExisting !== '') {
            params.skipExisting = formRef.current.skipExisting
        }
        if (formRef.current.targetDirectory !== '') {
            params.targetDirectory = formRef.current.targetDirectory
        }
        if (formRef.current.targetId !== '') {
            params.targetId = formRef.current.targetId
        }
        if (formRef.current.targetKind !== '') {
            params.targetKind = formRef.current.targetKind
        }
        if (formRef.current.updateImages !== '') {
            params.updateImages = formRef.current.updateImages
        }
        if (formRef.current.updateMetadata !== '') {
            params.updateMetadata = formRef.current.updateMetadata
        }
        if (formRef.current.updateVideos !== '') {
            params.updateVideos = formRef.current.updateVideos
        }
        navPush({ params, func: false })
        let details = {
            episodeOrder: formRef.current.episodeOrder,
            extractOnly: formRef.current.extractOnly,
            metadataId: formRef.current.metadataId,
            metadataSource: formRef.current.metadataSource,
            seasonOrder: formRef.current.seasonOrder,
            skipExisting: formRef.current.skipExisting,
            targetDirectory: formRef.current.targetDirectory,
            targetId: formRef.current.targetId,
            targetKind: formRef.current.targetKind,
            updateImages: formRef.current.updateImages,
            updateMetadata: formRef.current.updateMetadata,
            updateVideos: formRef.current.updateVideos,
        }
        return apiCall(details)
    }

    const jobButtons = [
        { name: 'Apply Directory Tag', apiCall: apiClient.createJobApplyDirectoryTag },
        { name: 'Clean File Records', apiCall: apiClient.createJobCleanFileRecords },
        { name: 'Delete Media Records', apiCall: apiClient.createJobDeleteMediaRecords },
        { name: 'Identify Unknown Media', apiCall: apiClient.createJobIdentifyUnknownMedia },
        { name: 'Read Media Files', apiCall: apiClient.createJobReadMediaFiles },
        { name: 'Refresh Guide', apiCall: apiClient.createJobChannelGuideRefresh },
        { name: 'Refresh Streamables', apiCall: apiClient.createJobStreamSourcesRefresh },
        { name: 'Regen Screencaps', apiCall: apiClient.createJobRegenScreencapThumbnails },
        { name: 'Sanitize File Properties', apiCall: apiClient.createJobSanitizeFileProperties },
        { name: 'Scan Shelves', apiCall: apiClient.createJobShelvesScan },
        { name: 'Update Media Files', apiCall: apiClient.createJobUpdateMediaFiles },
    ]

    const actionButtons = [
        { name: 'Close Transcode Sessions', apiCall: apiClient.closeAllTranscodeSessions },
        { name: 'Delete Cached Text', apiCall: apiClient.deleteAllCachedText },
        { name: 'Pause Sonarr Webhook', apiCall: apiClient.pauseSonarrWebhook },
        { name: 'Resume Sonarr Webhook', apiCall: apiClient.resumeSonarrWebhook },
    ]

    const runAction = async (item) => {
        if (actionRunning.current) {
            return
        }

        actionRunning.current = true
        setActionStatus(`${item.name} in progress`)
        try {
            const succeeded = await item.apiCall()
            setActionStatus(succeeded ? `${item.name} completed` : `${item.name} failed`)
        } catch {
            setActionStatus(`${item.name} failed`)
        } finally {
            actionRunning.current = false
        }
    }

    const applyExtractScreenshotsPreset = () => {
        setForm((prev) => ({
            ...prev,
            targetKind: prev.targetKind === '' || prev.targetKind === 'directory' ? '<show|season|episode>' : prev.targetKind,
            targetId: prev.targetId === '' || prev.targetId === 'Playlist:X' ? '<id>' : prev.targetId,
            updateImages: true,
            updateMetadata: false,
            updateVideos: false,
            skipExisting: false,
            extractOnly: true
        }))
        setHighlightedJob('Update Media Files')
    }

    const applyDirectoryTagPreset = () => {
        setForm((prev) => ({
            ...prev,
            targetDirectory: prev.targetDirectory === '' ? '<dir>' : prev.targetDirectory,
            targetKind: 'directory',
            targetId: prev.targetKind === 'directory' && prev.targetId !== '' ? prev.targetId : 'Playlist:X',
            updateImages: false,
            updateMetadata: true,
            updateVideos: false,
            skipExisting: false,
            extractOnly: false
        }))
        setHighlightedJob('Apply Directory Tag')
    }

    const presetButtons = [
        { name: 'Extract Screenshots', onPress: applyExtractScreenshotsPreset },
        { name: 'Apply Directory Tag', onPress: applyDirectoryTagPreset }
    ]

    const renderPresetItem = (item) => {
        return <C.SnowTextButton
            tall
            style={styles.presetButton}
            title={item.name}
            onPress={item.onPress}
        />
    }

    const renderActionItem = (item) => {
        return <C.SnowTextButton tall title={item.name} onPress={() => runAction(item)} />
    }

    const renderJobItem = (item) => {
        return <C.SnowTextButton
            tall
            style={item.name === highlightedJob ? styles.highlightedJobButton : null}
            title={item.name}
            onPress={() => {
                createJob(item.apiCall).then(job => {
                    navPush({
                        path: routes.adminJobDetails,
                        params: {
                            jobId: job.id
                        },
                        func: false
                    })
                })
            }}
        />
    }

    const changeForm = (key) => {
        return (val) => {
            setForm((prev) => {
                let result = { ...prev }
                result[key] = val
                return result
            })
        }
    }

    return (
        <>
            <C.SnowGrid
                focusStart
                focusKey="page-entry"
                itemsPerRow={4}
                items={jobButtons}
                renderItem={renderJobItem} />
            <C.SnowBreak />
            <C.SnowLabel>Action</C.SnowLabel>
            <C.SnowGrid
                focusKey="actions"
                itemsPerRow={4}
                items={actionButtons}
                renderItem={renderActionItem} />
            {actionStatus && <C.SnowLabel>{actionStatus}</C.SnowLabel>}
            <C.SnowBreak />
            <C.SnowLabel>Presets</C.SnowLabel>
            <C.SnowGrid
                focusKey="presets"
                itemsPerRow={4}
                items={presetButtons}
                renderItem={renderPresetItem} />
            <C.SnowBreak />
            <C.SnowGrid focusKey="payload" itemsPerRow={2}>
                <C.SnowLabel style={styles.fieldLabel}>Target Directory</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('targetDirectory')} value={form.targetDirectory} />
                <C.SnowLabel style={styles.fieldLabel}>Target Kind</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('targetKind')} value={form.targetKind} />
                <C.SnowLabel style={styles.fieldLabel}>Target Id</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('targetId')} value={form.targetId} />
                <C.SnowLabel style={styles.fieldLabel}>Metadata Id</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('metadataId')} value={form.metadataId} />
                <C.SnowLabel style={styles.fieldLabel}>Metadata Source</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('metadataSource')} value={form.metadataSource} />
                <C.SnowLabel style={styles.fieldLabel}>Season Order</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('seasonOrder')} value={form.seasonOrder} />
                <C.SnowLabel style={styles.fieldLabel}>Episode Order</C.SnowLabel>
                <C.SnowInput onValueChange={changeForm('episodeOrder')} value={form.episodeOrder} />
            </C.SnowGrid>
            <C.SnowGrid focusKey="underload" itemsPerRow={1}>
                <C.SnowToggle title="Update Images" onValueChange={changeForm('updateImages')} value={form.updateImages} />
                <C.SnowToggle title="Update Metadata" onValueChange={changeForm('updateMetadata')} value={form.updateMetadata} />
                <C.SnowToggle title="Update Videos" onValueChange={changeForm('updateVideos')} value={form.updateVideos} />
                <C.SnowToggle title="Skip Existing" onValueChange={changeForm('skipExisting')} value={form.skipExisting} />
                <C.SnowToggle title="Extract Only" onValueChange={changeForm('extractOnly')} value={form.extractOnly} />
            </C.SnowGrid>
        </>
    )
}
