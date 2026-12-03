<?php

declare(strict_types=1);

require_once __DIR__ . '/../services/MpiEngine.php';

/**
 * MpiController
 *
 * Menangani seluruh permintaan REST API untuk pengecekan kesehatan server,
 * daftar operasi MPI, dan eksekusi simulasi MPI.
 */
class MpiController
{
    private MpiEngine $engine;

    public function __construct()
    {
        $this->engine = new MpiEngine();
    }

    /**
     * GET /api/health
     */
    public function health(): void
    {
        sendJsonResponse(200, [
            'status' => 'ok',
            'service' => 'MPI-SimWeb Native PHP API',
            'php_version' => PHP_VERSION,
            'timestamp' => date(DATE_ATOM),
        ]);
    }

    /**
     * GET /api/mpi/operations
     */
    public function operations(): void
    {
        sendJsonResponse(200, [
            'status' => 'success',
            'operations' => $this->engine->getSupportedOperations(),
        ]);
    }

    /**
     * POST /api/mpi/run
     */
    public function run(): void
    {
        $rawBody = file_get_contents('php://input');
        $payload = json_decode($rawBody ?: '', true);

        if (!is_array($payload)) {
            sendJsonResponse(400, [
                'status' => 'error',
                'message' => 'Body request harus berupa JSON yang valid.',
            ]);
        }

        $operation = $payload['operation'] ?? null;
        if (!is_string($operation) || !$this->engine->isValidOperation($operation)) {
            sendJsonResponse(400, [
                'status' => 'error',
                'message' => 'Parameter operation tidak valid atau tidak didukung.',
            ]);
        }

        $commSize = $payload['comm_size'] ?? null;
        if (!is_int($commSize) || $commSize < 2 || $commSize > 8) {
            sendJsonResponse(400, [
                'status' => 'error',
                'message' => 'Parameter comm_size harus berupa bilangan bulat antara 2 hingga 8.',
            ]);
        }

        $rawData = $payload['data'] ?? null;
        if (!is_array($rawData) || count($rawData) < 2 || count($rawData) > 100) {
            sendJsonResponse(400, [
                'status' => 'error',
                'message' => 'Parameter data harus berupa array berisi 2 hingga 100 angka.',
            ]);
        }

        $normalizedData = [];
        foreach ($rawData as $item) {
            if (!is_int($item) && !is_float($item)) {
                sendJsonResponse(400, [
                    'status' => 'error',
                    'message' => 'Seluruh elemen dalam data harus berupa angka valid.',
                ]);
            }
            $normalizedData[] = $item;
        }

        $broadcastValue = null;
        if ($operation === 'bcast') {
            $rawBroadcast = $payload['broadcast_value'] ?? null;
            if (!is_int($rawBroadcast) && !is_float($rawBroadcast)) {
                sendJsonResponse(400, [
                    'status' => 'error',
                    'message' => 'Parameter broadcast_value wajib berupa angka untuk operasi MPI_Bcast.',
                ]);
            }
            $broadcastValue = $rawBroadcast;
        }

        $result = $this->engine->execute($operation, $commSize, $normalizedData, $broadcastValue);
        sendJsonResponse(200, $result);
    }
}
