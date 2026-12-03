<?php

declare(strict_types=1);

/**
 * MpiEngine
 *
 * Engine simulasi logika Message Passing Interface (MPI) berbasis Native PHP.
 * Merepresentasikan model Master-Worker (Rank 0 hingga Rank N-1), pembagian data,
 * pencatatan trace komunikasi antar-rank, dan perhitungan hasil akhir.
 */
class MpiEngine
{
    /**
     * Daftar operasi MPI yang didukung oleh sistem.
     *
     * @return array<int, array<string, mixed>>
     */
    public function getSupportedOperations(): array
    {
        return [
            [
                'id' => 'scatter_reduce_sum',
                'name' => 'Scatter + Reduce (MPI_SUM)',
                'primitives' => ['MPI_Scatter', 'MPI_Reduce'],
                'requires_broadcast' => false,
                'description' => 'Rank 0 memecah array data secara merata ke seluruh rank, tiap rank menjumlahkan data lokalnya, lalu MPI_Reduce menggabungkan total akhir ke Rank 0.',
            ],
            [
                'id' => 'scatter_gather',
                'name' => 'Scatter + Gather (Kuadrat Paralel)',
                'primitives' => ['MPI_Scatter', 'MPI_Gather'],
                'requires_broadcast' => false,
                'description' => 'Rank 0 membagi array dengan MPI_Scatter, setiap rank menghitung kuadrat elemen lokalnya, lalu MPI_Gather mengumpulkan seluruh hasil ke Rank 0.',
            ],
            [
                'id' => 'p2p_send_recv',
                'name' => 'Point-to-Point (MPI_Send & MPI_Recv)',
                'primitives' => ['MPI_Send', 'MPI_Recv'],
                'requires_broadcast' => false,
                'description' => 'Rank 0 mengirim potongan data satu per satu secara eksplisit ke setiap worker (MPI_Send) dan menerima hasil parsialnya kembali (MPI_Recv).',
            ],
            [
                'id' => 'bcast',
                'name' => 'Broadcast (MPI_Bcast)',
                'primitives' => ['MPI_Bcast', 'MPI_Reduce'],
                'requires_broadcast' => true,
                'description' => 'Rank 0 menyiarkan satu nilai konstanta pengali ke seluruh rank melalui MPI_Bcast, tiap rank mengalikan data lokalnya, lalu hasilnya digabungkan.',
            ],
        ];
    }

    /**
     * Mengecek apakah ID operasi terdaftar.
     */
    public function isValidOperation(string $operation): bool
    {
        foreach ($this->getSupportedOperations() as $item) {
            if ($item['id'] === $operation) {
                return true;
            }
        }

        return false;
    }

    /**
     * Menjalankan simulasi MPI dan mengembalikan struktur rank, trace komunikasi, dan hasil akhir.
     *
     * @param array<int, float|int> $data
     * @return array<string, mixed>
     */
    public function execute(string $operation, int $commSize, array $data, float|int|null $broadcastValue = null): array
    {
        $startTime = hrtime(true);
        $chunks = $this->partitionData($data, $commSize);

        $result = match ($operation) {
            'scatter_reduce_sum' => $this->runScatterReduceSum($commSize, $chunks),
            'scatter_gather' => $this->runScatterGather($commSize, $chunks),
            'p2p_send_recv' => $this->runPointToPoint($commSize, $chunks),
            'bcast' => $this->runBroadcast($commSize, $chunks, (float) ($broadcastValue ?? 1)),
            default => throw new InvalidArgumentException("Operasi MPI tidak dikenali: {$operation}"),
        };

        $elapsedMs = round((hrtime(true) - $startTime) / 1_000_000, 3);

        return [
            'status' => 'success',
            'meta' => [
                'operation' => $operation,
                'comm_size' => $commSize,
                'input_length' => count($data),
                'total_messages' => $result['total_messages'],
                'execution_time_ms' => $elapsedMs,
            ],
            'ranks' => $result['ranks'],
            'trace' => $result['trace'],
            'final_result' => $result['final_result'],
        ];
    }

    /**
     * Membagi array input menjadi N chunk secara seimbang untuk Rank 0..N-1.
     *
     * @param array<int, float|int> $data
     * @return array<int, array<int, float|int>>
     */
    private function partitionData(array $data, int $commSize): array
    {
        $total = count($data);
        $baseSize = intdiv($total, $commSize);
        $remainder = $total % $commSize;

        $chunks = [];
        $offset = 0;

        for ($rank = 0; $rank < $commSize; $rank++) {
            $length = $baseSize + ($rank < $remainder ? 1 : 0);
            $chunks[$rank] = array_slice($data, $offset, $length);
            $offset += $length;
        }

        return $chunks;
    }

    /**
     * Skenario 1: MPI_Scatter + MPI_Reduce (MPI_SUM).
     *
     * @param array<int, array<int, float|int>> $chunks
     * @return array<string, mixed>
     */
    private function runScatterReduceSum(int $commSize, array $chunks): array
    {
        $trace = [];
        $ranks = [];
        $step = 1;
        $messageCount = 0;

        for ($rank = 0; $rank < $commSize; $rank++) {
            $chunk = $chunks[$rank];
            if ($rank === 0) {
                $trace[] = $this->makeTrace(
                    $step++,
                    'MPI_Scatter',
                    0,
                    0,
                    $chunk,
                    sprintf('[Rank 0] MPI_Scatter: mempertahankan chunk lokal %s di Master', $this->formatArray($chunk))
                );
            } else {
                $messageCount++;
                $trace[] = $this->makeTrace(
                    $step++,
                    'MPI_Scatter',
                    0,
                    $rank,
                    $chunk,
                    sprintf('[Rank 0 -> Rank %d] MPI_Scatter mengirim chunk %s', $rank, $this->formatArray($chunk))
                );
            }
        }

        $partialSums = [];
        for ($rank = 0; $rank < $commSize; $rank++) {
            $partial = $this->normalizeNumber(array_sum($chunks[$rank]));
            $partialSums[$rank] = $partial;
            $ranks[] = [
                'rank' => $rank,
                'role' => $rank === 0 ? 'Master' : 'Worker',
                'local_data' => $chunks[$rank],
                'partial_result' => $partial,
            ];
            $trace[] = $this->makeTrace(
                $step++,
                'LOCAL_COMPUTE',
                $rank,
                $rank,
                $partial,
                sprintf('[Rank %d] Menghitung penjumlahan lokal %s = %s', $rank, $this->formatArray($chunks[$rank]), (string) $partial)
            );
        }

        for ($rank = 1; $rank < $commSize; $rank++) {
            $messageCount++;
            $trace[] = $this->makeTrace(
                $step++,
                'MPI_Reduce',
                $rank,
                0,
                $partialSums[$rank],
                sprintf('[Rank %d -> Rank 0] MPI_Reduce (MPI_SUM) mengirim nilai parsial %s', $rank, (string) $partialSums[$rank])
            );
        }

        $finalSum = $this->normalizeNumber(array_sum($partialSums));
        $trace[] = $this->makeTrace(
            $step,
            'MPI_Finalize',
            0,
            0,
            $finalSum,
            sprintf('[Rank 0] MPI_Reduce selesai. Total agregasi akhir = %s', (string) $finalSum)
        );

        return [
            'ranks' => $ranks,
            'trace' => $trace,
            'total_messages' => $messageCount,
            'final_result' => $finalSum,
        ];
    }

    /**
     * Skenario 2: MPI_Scatter + MPI_Gather (Kuadrat per elemen).
     *
     * @param array<int, array<int, float|int>> $chunks
     * @return array<string, mixed>
     */
    private function runScatterGather(int $commSize, array $chunks): array
    {
        $trace = [];
        $ranks = [];
        $step = 1;
        $messageCount = 0;

        for ($rank = 0; $rank < $commSize; $rank++) {
            $chunk = $chunks[$rank];
            if ($rank === 0) {
                $trace[] = $this->makeTrace(
                    $step++,
                    'MPI_Scatter',
                    0,
                    0,
                    $chunk,
                    sprintf('[Rank 0] MPI_Scatter: menyimpan chunk lokal %s', $this->formatArray($chunk))
                );
            } else {
                $messageCount++;
                $trace[] = $this->makeTrace(
                    $step++,
                    'MPI_Scatter',
                    0,
                    $rank,
                    $chunk,
                    sprintf('[Rank 0 -> Rank %d] MPI_Scatter mengirim chunk %s', $rank, $this->formatArray($chunk))
                );
            }
        }

        $gathered = [];
        $squaredPerRank = [];

        for ($rank = 0; $rank < $commSize; $rank++) {
            $squared = array_map(fn (float|int $val): float|int => $this->normalizeNumber($val * $val), $chunks[$rank]);
            $squaredPerRank[$rank] = $squared;
            $ranks[] = [
                'rank' => $rank,
                'role' => $rank === 0 ? 'Master' : 'Worker',
                'local_data' => $chunks[$rank],
                'partial_result' => $squared,
            ];
            $trace[] = $this->makeTrace(
                $step++,
                'LOCAL_COMPUTE',
                $rank,
                $rank,
                $squared,
                sprintf('[Rank %d] Mengkuadratkan elemen lokal %s -> %s', $rank, $this->formatArray($chunks[$rank]), $this->formatArray($squared))
            );
        }

        $gathered = array_merge($gathered, $squaredPerRank[0]);
        for ($rank = 1; $rank < $commSize; $rank++) {
            $messageCount++;
            $gathered = array_merge($gathered, $squaredPerRank[$rank]);
            $trace[] = $this->makeTrace(
                $step++,
                'MPI_Gather',
                $rank,
                0,
                $squaredPerRank[$rank],
                sprintf('[Rank %d -> Rank 0] MPI_Gather mengirim hasil %s', $rank, $this->formatArray($squaredPerRank[$rank]))
            );
        }

        $trace[] = $this->makeTrace(
            $step,
            'MPI_Finalize',
            0,
            0,
            $gathered,
            sprintf('[Rank 0] MPI_Gather selesai. Array tergabung = %s', $this->formatArray($gathered))
        );

        return [
            'ranks' => $ranks,
            'trace' => $trace,
            'total_messages' => $messageCount,
            'final_result' => $gathered,
        ];
    }

    /**
     * Skenario 3: Point-to-Point (MPI_Send & MPI_Recv).
     *
     * @param array<int, array<int, float|int>> $chunks
     * @return array<string, mixed>
     */
    private function runPointToPoint(int $commSize, array $chunks): array
    {
        $trace = [];
        $ranks = [];
        $step = 1;
        $messageCount = 0;

        for ($rank = 1; $rank < $commSize; $rank++) {
            $messageCount++;
            $trace[] = $this->makeTrace(
                $step++,
                'MPI_Send',
                0,
                $rank,
                $chunks[$rank],
                sprintf('[Rank 0 -> Rank %d] MPI_Send (tag=100) mengirim tugas %s', $rank, $this->formatArray($chunks[$rank]))
            );
        }

        $partialSums = [];
        for ($rank = 0; $rank < $commSize; $rank++) {
            $sum = $this->normalizeNumber(array_sum($chunks[$rank]));
            $partialSums[$rank] = $sum;
            $ranks[] = [
                'rank' => $rank,
                'role' => $rank === 0 ? 'Master' : 'Worker',
                'local_data' => $chunks[$rank],
                'partial_result' => $sum,
            ];
            $trace[] = $this->makeTrace(
                $step++,
                'LOCAL_COMPUTE',
                $rank,
                $rank,
                $sum,
                sprintf('[Rank %d] Memproses tugas lokal %s -> hasil = %s', $rank, $this->formatArray($chunks[$rank]), (string) $sum)
            );
        }

        for ($rank = 1; $rank < $commSize; $rank++) {
            $messageCount++;
            $trace[] = $this->makeTrace(
                $step++,
                'MPI_Recv',
                $rank,
                0,
                $partialSums[$rank],
                sprintf('[Rank %d -> Rank 0] MPI_Recv (tag=200) menerima hasil parsial %s', $rank, (string) $partialSums[$rank])
            );
        }

        $total = $this->normalizeNumber(array_sum($partialSums));
        $trace[] = $this->makeTrace(
            $step,
            'MPI_Finalize',
            0,
            0,
            $total,
            sprintf('[Rank 0] Seluruh MPI_Recv selesai. Akumulasi akhir = %s', (string) $total)
        );

        return [
            'ranks' => $ranks,
            'trace' => $trace,
            'total_messages' => $messageCount,
            'final_result' => $total,
        ];
    }

    /**
     * Skenario 4: Collective Broadcast (MPI_Bcast) + Reduksi total.
     *
     * @param array<int, array<int, float|int>> $chunks
     * @return array<string, mixed>
     */
    private function runBroadcast(int $commSize, array $chunks, float $multiplier): array
    {
        $trace = [];
        $ranks = [];
        $step = 1;
        $messageCount = 0;
        $normalizedMultiplier = $this->normalizeNumber($multiplier);

        for ($rank = 1; $rank < $commSize; $rank++) {
            $messageCount++;
            $trace[] = $this->makeTrace(
                $step++,
                'MPI_Bcast',
                0,
                $rank,
                $normalizedMultiplier,
                sprintf('[Rank 0 -> Rank %d] MPI_Bcast menyiarkan pengali = %s', $rank, (string) $normalizedMultiplier)
            );
        }

        $partialTotals = [];
        for ($rank = 0; $rank < $commSize; $rank++) {
            $scaled = array_map(
                fn (float|int $val): float|int => $this->normalizeNumber($val * $normalizedMultiplier),
                $chunks[$rank]
            );
            $partialSum = $this->normalizeNumber(array_sum($scaled));
            $partialTotals[$rank] = $partialSum;

            $ranks[] = [
                'rank' => $rank,
                'role' => $rank === 0 ? 'Master' : 'Worker',
                'local_data' => $chunks[$rank],
                'partial_result' => [
                    'multiplier' => $normalizedMultiplier,
                    'scaled' => $scaled,
                    'sum' => $partialSum,
                ],
            ];

            $trace[] = $this->makeTrace(
                $step++,
                'LOCAL_COMPUTE',
                $rank,
                $rank,
                $scaled,
                sprintf(
                    '[Rank %d] Mengalikan %s dengan %s -> %s (subtotal = %s)',
                    $rank,
                    $this->formatArray($chunks[$rank]),
                    (string) $normalizedMultiplier,
                    $this->formatArray($scaled),
                    (string) $partialSum
                )
            );
        }

        for ($rank = 1; $rank < $commSize; $rank++) {
            $messageCount++;
            $trace[] = $this->makeTrace(
                $step++,
                'MPI_Reduce',
                $rank,
                0,
                $partialTotals[$rank],
                sprintf('[Rank %d -> Rank 0] MPI_Reduce mengirim subtotal %s', $rank, (string) $partialTotals[$rank])
            );
        }

        $finalTotal = $this->normalizeNumber(array_sum($partialTotals));
        $trace[] = $this->makeTrace(
            $step,
            'MPI_Finalize',
            0,
            0,
            $finalTotal,
            sprintf('[Rank 0] Broadcast & reduksi selesai. Total akhir = %s', (string) $finalTotal)
        );

        return [
            'ranks' => $ranks,
            'trace' => $trace,
            'total_messages' => $messageCount,
            'final_result' => $finalTotal,
        ];
    }

    /**
     * Membuat struktur satu langkah trace komunikasi MPI.
     *
     * @return array<string, mixed>
     */
    private function makeTrace(
        int $step,
        string $primitive,
        int $fromRank,
        int $toRank,
        mixed $payload,
        string $log
    ): array {
        return [
            'step' => $step,
            'primitive' => $primitive,
            'from_rank' => $fromRank,
            'to_rank' => $toRank,
            'payload' => $payload,
            'log' => $log,
        ];
    }

    private function normalizeNumber(float|int $value): float|int
    {
        if (is_int($value)) {
            return $value;
        }

        $rounded = round($value, 4);
        return floor($rounded) === $rounded ? (int) $rounded : $rounded;
    }

    /**
     * @param array<int, float|int> $values
     */
    private function formatArray(array $values): string
    {
        return '[' . implode(', ', array_map(static fn ($v): string => (string) $v, $values)) . ']';
    }
}
