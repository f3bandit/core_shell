// Fast file loading into a stock core (Coreshell core patch), placed into the stock core by nextpnr (NPNR_BASE_RBF).
// Copyright (c) 2026 f3bandit. Licensed under the Apache License 2.0 (LICENSE, NOTICE).
//
// Main sends a core its files (ROMs) word by word over the HPS GPIO bus: hps_io's FIO protocol, three register
// writes and a handshake per 16-bit word (~1.5 MB/s). This block lets Main stream the data words instead through
// the HPS's lightweight bridge (an AXI write anywhere in 0xFF200000..0xFF3FFFFF, 32 bits = two words, low half
// first), and plays them into the core's own hps_io exactly the way Main does: it takes over the inputs of the core's
// GPIO synchronisers for data (GPO 15:0) and strobe (GPO 17) and follows hps_io's acknowledge (GPI 17), so the core,
// its hps_io and every wait it asks for are unchanged. Everything else (the FIO commands, the start and end of a file)
// still goes through the GPIO bus from Main.
//
//   GPO 21 (unused by stock cores): fast mode. While it's 1 this block drives data and strobe; Main keeps GPO 17 at 0.
//   GPI 25 (always 0 in stock cores): 1 = fast mode on and everything sent has been played (also how Main knows the
//   core has this patch before it touches the bridge). Fast mode is never on while Main reads the core magic.
// Clock: the core's own 50 MHz global (a board clock pin), shared (NPNR_SHARE); the bridge's clock is the same.
//
// GAP (clocks, from the core's map: polarity.txt): the least time from one word's strobe to the next. 0 = as fast
// as hps_io acknowledges. For cores that write each word on to SDRAM without asking hps_io to wait (jtframe's
// download keeps only two bytes while its SDRAM is busy): they rely on Main's own pace.

(* blackbox *) module MISTRAL_TAP (output Q);   endmodule  // a base node read (NPNR_TAPS)
(* blackbox *) module MISTRAL_SINK (input D);   endmodule  // a base node taken over (NPNR_SINKS)

module top #(parameter integer GAP = 0);
	wire clk;
	(* keep, PIN = "CLK50" *) MISTRAL_TAP t_clk (.Q(clk));
	(* keep, NODE = "LWCLK" *) MISTRAL_SINK s_lwclk (.D(clk));

	// ---------------------------------------------------------------- the GPIO bus
	wire [15:0] go;                  // Main's GPO 15:0 (data)
	wire go17, go21, ack_in;
	(* keep, PIN = "GO0" *)  MISTRAL_TAP t_go0  (.Q(go[0]));
	(* keep, PIN = "GO1" *)  MISTRAL_TAP t_go1  (.Q(go[1]));
	(* keep, PIN = "GO2" *)  MISTRAL_TAP t_go2  (.Q(go[2]));
	(* keep, PIN = "GO3" *)  MISTRAL_TAP t_go3  (.Q(go[3]));
	(* keep, PIN = "GO4" *)  MISTRAL_TAP t_go4  (.Q(go[4]));
	(* keep, PIN = "GO5" *)  MISTRAL_TAP t_go5  (.Q(go[5]));
	(* keep, PIN = "GO6" *)  MISTRAL_TAP t_go6  (.Q(go[6]));
	(* keep, PIN = "GO7" *)  MISTRAL_TAP t_go7  (.Q(go[7]));
	(* keep, PIN = "GO8" *)  MISTRAL_TAP t_go8  (.Q(go[8]));
	(* keep, PIN = "GO9" *)  MISTRAL_TAP t_go9  (.Q(go[9]));
	(* keep, PIN = "GO10" *) MISTRAL_TAP t_go10 (.Q(go[10]));
	(* keep, PIN = "GO11" *) MISTRAL_TAP t_go11 (.Q(go[11]));
	(* keep, PIN = "GO12" *) MISTRAL_TAP t_go12 (.Q(go[12]));
	(* keep, PIN = "GO13" *) MISTRAL_TAP t_go13 (.Q(go[13]));
	(* keep, PIN = "GO14" *) MISTRAL_TAP t_go14 (.Q(go[14]));
	(* keep, PIN = "GO15" *) MISTRAL_TAP t_go15 (.Q(go[15]));
	(* keep, PIN = "GO17" *) MISTRAL_TAP t_go17 (.Q(go17));
	(* keep, PIN = "GO21" *) MISTRAL_TAP t_go21 (.Q(go21));
	(* keep, PIN = "ACK" *)  MISTRAL_TAP t_ack  (.Q(ack_in));   // hps_io's acknowledge (GPI 17's source)

	// ---------------------------------------------------------------- the lightweight bridge (AXI3, 32 bits)
	wire        awvalid, wvalid, wlast, bready;
	wire [11:0] awid;
	wire [31:0] wdata;
	(* keep, PIN = "AWVALID" *) MISTRAL_TAP t_awvalid (.Q(awvalid));
	(* keep, PIN = "WVALID" *)  MISTRAL_TAP t_wvalid  (.Q(wvalid));
	(* keep, PIN = "WLAST" *)   MISTRAL_TAP t_wlast   (.Q(wlast));
	(* keep, PIN = "BREADY" *)  MISTRAL_TAP t_bready  (.Q(bready));
	genvar gi;
	generate
		for (gi = 0; gi < 12; gi = gi + 1) begin : g_awid
			(* keep, PIN = $sformatf("AWID%0d", gi) *) MISTRAL_TAP t (.Q(awid[gi]));
		end
		for (gi = 0; gi < 32; gi = gi + 1) begin : g_wdata
			(* keep, PIN = $sformatf("WDATA%0d", gi) *) MISTRAL_TAP t (.Q(wdata[gi]));
		end
	endgenerate

	// ---------------------------------------------------------------- synchronisers (Main's bits and hps_io's ack)
	reg [1:0] mode_s = 2'b00, ack_s = 2'b00;
	always @(posedge clk) begin
		mode_s <= {mode_s[0], go21};
		ack_s  <= {ack_s[0], ack_in};
	end
	wire mode = mode_s[1];
	wire ack  = ack_s[1];

	// ---------------------------------------------------------------- AXI write slave into one 32-bit holding register
	// (the bridge waits while it's full: the words go out no faster than hps_io takes them anyway)
	reg        aw_got = 1'b0, b_pend = 1'b0, full = 1'b0;
	reg [11:0] id = 12'd0;
	reg [31:0] head = 32'd0;
	wire       empty = ~full;
	wire       awready = ~aw_got & ~b_pend;
	wire       wready  = aw_got & ~full;
	wire       push = wvalid & wready;
	reg        pop;
	always @(posedge clk) begin
		if (awvalid & awready) begin aw_got <= 1'b1; id <= awid; end
		if (push) begin
			head <= wdata; full <= 1'b1;
			if (wlast) begin aw_got <= 1'b0; b_pend <= 1'b1; end
		end else if (pop) full <= 1'b0;
		if (b_pend & bready) b_pend <= 1'b0;
	end

	// ---------------------------------------------------------------- Main's handshake, one word at a time
	localparam S_IDLE = 2'd0, S_SET = 2'd1, S_RISE = 2'd2;
	reg  [1:0] st = S_IDLE;
	reg [15:0] dout = 16'd0;
	reg        strobe = 1'b0, half = 1'b0;
	reg  [1:0] wait_n = 2'd0;
	// clocks since the last strobe, up to GAP
	localparam GW = GAP > 1 ? $clog2(GAP + 1) : 1;
	reg [GW-1:0] since = {GW{1'b0}};
	wire spaced = GAP == 0 || since == GAP[GW-1:0];
	always @(posedge clk)
		if (st == S_SET && wait_n == 2'd0 && !ack && spaced) since <= {GW{1'b0}};
		else if (!spaced) since <= since + 1'd1;
	always @(posedge clk) begin
		pop <= 1'b0;
		if (!mode) begin
			st <= S_IDLE; strobe <= 1'b0; half <= 1'b0;
		end else case (st)
			S_IDLE: if (!empty && !pop) begin          // the next word, strobe low: data first, as Main does
				dout <= half ? head[31:16] : head[15:0];
				wait_n <= 2'd3; st <= S_SET;
			end
			S_SET: if (wait_n != 2'd0) wait_n <= wait_n - 2'd1;
			       else if (!ack && spaced) begin strobe <= 1'b1; st <= S_RISE; end
			S_RISE: if (ack) begin                      // hps_io took it (and any wait it asked for is over)
				strobe <= 1'b0;
				if (half) pop <= 1'b1;
				half <= ~half; st <= S_IDLE;
			end
			default: st <= S_IDLE;
		endcase
	end
	wire busy = ~empty | (st != S_IDLE) | aw_got | b_pend | pop;

	// ---------------------------------------------------------------- the core's GPIO synchronisers' inputs
	wire [15:0] d_out;
	generate
		for (gi = 0; gi < 16; gi = gi + 1) begin : g_d
			assign d_out[gi] = mode ? dout[gi] : go[gi];
			(* keep, NODE = $sformatf("D%0d", gi) *) MISTRAL_SINK s (.D(d_out[gi]));
		end
	endgenerate
	wire d17 = mode ? strobe : go17;
	(* keep, NODE = "D17" *) MISTRAL_SINK s_d17 (.D(d17));
	// GPI 25's input keeps the stock core's inverter (it makes the bit a constant 0 there), so the node gets ~status
	wire status = mode & ~busy;
	(* keep, NODE = "ST" *) MISTRAL_SINK s_st (.D(~status));

	// ---------------------------------------------------------------- bridge outputs (no reads: never used)
	(* keep, NODE = "AWREADY" *) MISTRAL_SINK s_awready (.D(awready));
	(* keep, NODE = "WREADY" *)  MISTRAL_SINK s_wready  (.D(wready));
	(* keep, NODE = "BVALID" *)  MISTRAL_SINK s_bvalid  (.D(b_pend));
	(* keep, NODE = "BRESP0" *)  MISTRAL_SINK s_bresp0  (.D(1'b0));
	(* keep, NODE = "BRESP1" *)  MISTRAL_SINK s_bresp1  (.D(1'b0));
	(* keep, NODE = "ARREADY" *) MISTRAL_SINK s_arready (.D(1'b0));
	(* keep, NODE = "RVALID" *)  MISTRAL_SINK s_rvalid  (.D(1'b0));
	generate
		for (gi = 0; gi < 12; gi = gi + 1) begin : g_bid
			(* keep, NODE = $sformatf("BID%0d", gi) *) MISTRAL_SINK s (.D(id[gi]));
		end
	endgenerate
endmodule
